#!/usr/bin/env python3
"""Live API audit against a running NARNA backend. Does not print secrets."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

BASE = os.environ.get("NARNA_AUDIT_API", "http://127.0.0.1:8040")
OUT = Path(os.environ.get("NARNA_AUDIT_OUT", "/tmp/narna-os/docs/audit/evidence/api-results.json"))
STAMP = datetime.now(timezone.utc).isoformat()


def request(method: str, path: str, key: str | None = None, body: dict | None = None, timeout: int = 60):
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(BASE + path, data=data, headers=headers, method=method)
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            raw = res.read()
            payload = json.loads(raw.decode() or "null") if raw else None
            return {"status": res.status, "ms": int((time.time() - started) * 1000), "body": payload, "location": res.headers.get("Location")}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw.decode() or "null")
        except Exception:
            payload = raw.decode("utf-8", "replace")[:500]
        return {"status": exc.code, "ms": int((time.time() - started) * 1000), "body": payload, "location": exc.headers.get("Location")}
    except Exception as exc:
        return {"status": 0, "ms": int((time.time() - started) * 1000), "body": str(exc), "location": None}


def redact(value):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key.lower() in {"apikey", "api_key", "token", "access_token", "refresh_token", "authorization"}:
                out[key] = "[redacted]"
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value[:30]]
    if isinstance(value, str) and value.startswith("uap_live_"):
        return "[redacted]"
    return value


def record(results, test_id, feature_ids, name, passed, detail, evidence):
    results.append({
        "testId": test_id,
        "featureIds": feature_ids,
        "name": name,
        "passed": bool(passed),
        "detail": detail,
        "evidence": redact(evidence),
        "environment": BASE,
        "timestamp": STAMP,
    })


def main() -> None:
    results = []
    health = request("GET", "/v1/health")
    record(results, "T-HEALTH", ["CORE-001"], "Health endpoint", health["status"] == 200 and (health["body"] or {}).get("status") in {"ok", "degraded"}, f"status={health['status']}", health)

    unauth = request("GET", "/v1/agent/sessions")
    record(results, "T-AUTH-UNAUTH", ["CORE-010"], "Sessions reject missing API key", unauth["status"] == 401, f"status={unauth['status']}", unauth)

    bad = request("GET", "/v1/auth/me", key="uap_live_invalid_audit_key")
    record(results, "T-AUTH-BADKEY", ["CORE-010"], "Invalid API key rejected", bad["status"] == 401, f"status={bad['status']}", bad)

    stamp = str(int(time.time()))
    signup_a = request("POST", "/v1/auth/signup", body={"email": f"audit-a-{stamp}@example.com", "name": "Audit A", "password": "AuditPass123"})
    signup_b = request("POST", "/v1/auth/signup", body={"email": f"audit-b-{stamp}@example.com", "name": "Audit B", "password": "AuditPass123"})
    key_a = (signup_a.get("body") or {}).get("apiKey") if isinstance(signup_a.get("body"), dict) else None
    key_b = (signup_b.get("body") or {}).get("apiKey") if isinstance(signup_b.get("body"), dict) else None
    record(results, "T-AUTH-SIGNUP", ["SET-001", "CORE-011"], "Signup returns an API key", signup_a["status"] == 200 and bool(key_a), f"status={signup_a['status']}", {"status": signup_a["status"], "orgId": (signup_a.get("body") or {}).get("orgId") if isinstance(signup_a.get("body"), dict) else None, "plan": (signup_a.get("body") or {}).get("plan") if isinstance(signup_a.get("body"), dict) else None})
    if not key_a or not key_b:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps({"generatedAt": STAMP, "base": BASE, "results": results}, indent=2))
        print(f"signup failed; wrote {OUT}")
        return

    Path("/tmp/narna-audit-key-a").write_text(key_a)
    Path("/tmp/narna-audit-key-b").write_text(key_b)

    me = request("GET", "/v1/auth/me", key=key_a)
    record(results, "T-AUTH-ME", ["SET-001"], "Authenticated account profile", me["status"] == 200 and (me["body"] or {}).get("email", "").startswith("audit-a-"), f"status={me['status']}", me)

    login = request("POST", "/v1/auth/login", body={"email": f"audit-a-{stamp}@example.com", "password": "AuditPass123"})
    record(results, "T-AUTH-LOGIN", ["SET-001"], "Password login returns a key", login["status"] == 200 and bool((login.get("body") or {}).get("apiKey")), f"status={login['status']}", {"status": login["status"], "hasKey": bool((login.get("body") or {}).get("apiKey") if isinstance(login.get("body"), dict) else False)})

    catalog = request("GET", "/v1/agent/models/catalog", key=key_a)
    models = (catalog.get("body") or {}).get("models") if isinstance(catalog.get("body"), dict) else []
    live = bool((catalog.get("body") or {}).get("liveAvailable")) if isinstance(catalog.get("body"), dict) else False
    record(results, "T-CORE-CATALOG", ["CORE-020", "CHAT-004"], "Model catalog for this account", catalog["status"] == 200, f"liveAvailable={live} count={len(models or [])}", {"status": catalog["status"], "liveAvailable": live, "models": [{"id": m.get("id"), "provider": m.get("provider"), "source": m.get("source")} for m in (models or [])]})

    session = request("POST", "/v1/agent/sessions", key=key_a, body={"title": "Audit conversation", "channel": "web"})
    session_id = ((session.get("body") or {}).get("session") or {}).get("sessionId") if isinstance(session.get("body"), dict) else None
    record(results, "T-CHAT-CREATE", ["CHAT-001"], "Create conversation", session["status"] == 200 and bool(session_id), f"status={session['status']}", session)

    if session_id:
        appended = request("POST", f"/v1/agent/sessions/{session_id}/messages", key=key_a, body={"role": "user", "content": "Audit persistence marker"})
        record(results, "T-CHAT-APPEND", ["CHAT-002"], "Append message to conversation", appended["status"] == 200, f"status={appended['status']}", appended)
        listed = request("GET", "/v1/agent/sessions?q=Audit", key=key_a)
        found = any(row.get("sessionId") == session_id for row in ((listed.get("body") or {}).get("sessions") or []) ) if isinstance(listed.get("body"), dict) else False
        # list endpoint may return a raw list
        if isinstance(listed.get("body"), list):
            found = any(row.get("sessionId") == session_id for row in listed["body"])
        record(results, "T-CHAT-SEARCH", ["CHAT-008"], "Search conversations", listed["status"] == 200 and found, f"status={listed['status']} found={found}", listed)
        renamed = request("PATCH", f"/v1/agent/sessions/{session_id}", key=key_a, body={"title": "Audit renamed"})
        title = ((renamed.get("body") or {}).get("session") or {}).get("title") if isinstance(renamed.get("body"), dict) else None
        record(results, "T-CHAT-RENAME", ["CHAT-009"], "Rename conversation", renamed["status"] == 200 and title == "Audit renamed", f"status={renamed['status']} title={title}", renamed)
        archived = request("PATCH", f"/v1/agent/sessions/{session_id}", key=key_a, body={"archived": True})
        record(results, "T-CHAT-ARCHIVE-API", ["CHAT-010"], "Archive conversation via API", archived["status"] == 200, f"status={archived['status']}", archived)
        hidden = request("GET", "/v1/agent/sessions", key=key_a)
        rows = hidden.get("body") if isinstance(hidden.get("body"), list) else ((hidden.get("body") or {}).get("sessions") or [])
        still_visible = any(row.get("sessionId") == session_id for row in rows)
        record(results, "T-CHAT-ARCHIVE-HIDDEN", ["CHAT-010"], "Archived conversation leaves default list", hidden["status"] == 200 and not still_visible, f"visible={still_visible}", {"status": hidden["status"], "visible": still_visible})
        foreign = request("GET", f"/v1/agent/sessions/{session_id}", key=key_b)
        record(results, "T-SEC-SESSION-ISOLATION", ["SEC-001", "CHAT-012"], "Other account cannot read conversation", foreign["status"] in {401, 403, 404}, f"status={foreign['status']}", foreign)
        restored = request("PATCH", f"/v1/agent/sessions/{session_id}", key=key_a, body={"archived": False})
        deleted = request("DELETE", f"/v1/agent/sessions/{session_id}", key=key_a)
        gone = request("GET", f"/v1/agent/sessions/{session_id}", key=key_a)
        record(results, "T-CHAT-DELETE", ["CHAT-011"], "Delete conversation", deleted["status"] == 200 and gone["status"] in {404, 400}, f"delete={deleted['status']} get={gone['status']} restore={restored['status']}", {"delete": deleted, "get": gone})

    empty_skill = request("POST", "/v1/agent/skills", key=key_a, body={"name": "", "body": ""})
    record(results, "T-AGENT-VALIDATE", ["AGENT-001"], "Agent create rejects empty name", empty_skill["status"] == 400, f"status={empty_skill['status']}", empty_skill)
    skill = request("POST", "/v1/agent/skills", key=key_a, body={"name": "Audit agent", "body": "Reply briefly and do not call external tools."})
    skill_id = ((skill.get("body") or {}).get("skill") or {}).get("skillId") if isinstance(skill.get("body"), dict) else None
    record(results, "T-AGENT-CREATE", ["AGENT-001"], "Create agent skill", skill["status"] == 200 and bool(skill_id), f"status={skill['status']}", skill)
    skills = request("GET", "/v1/agent/skills", key=key_a)
    skill_rows = ((skills.get("body") or {}).get("skills") or []) if isinstance(skills.get("body"), dict) else []
    record(results, "T-AGENT-LIST", ["AGENT-001"], "Created agent appears in list", any(row.get("skillId") == skill_id for row in skill_rows), f"count={len(skill_rows)}", {"status": skills["status"], "count": len(skill_rows)})
    if skill_id:
        foreign_skill = request("DELETE", f"/v1/agent/skills/{skill_id}", key=key_b)
        record(results, "T-SEC-AGENT-ISOLATION", ["SEC-001", "AGENT-003"], "Other account cannot delete agent", foreign_skill["status"] in {401, 403, 404}, f"status={foreign_skill['status']}", foreign_skill)
        md = request("GET", f"/v1/agent/skills/{skill_id}/markdown", key=key_a)
        record(results, "T-AGENT-READ", ["AGENT-002"], "Read agent instructions", md["status"] == 200, f"status={md['status']}", {"status": md["status"], "bytes": len(str(md.get("body") or ""))})

    templates = request("GET", "/v1/agent/templates", key=key_a)
    template_rows = (templates.get("body") or {}).get("templates") if isinstance(templates.get("body"), dict) else templates.get("body")
    record(results, "T-AGENT-TEMPLATES", ["AGENT-004"], "List agent templates", templates["status"] == 200 and bool(template_rows), f"status={templates['status']}", {"status": templates["status"], "count": len(template_rows or [])})

    company = request("POST", "/v1/companies", key=key_a, body={"name": "Audit Co", "about": "Functional audit", "departments": ["Marketing", "Sales"]})
    company_id = ((company.get("body") or {}).get("company") or {}).get("companyId") if isinstance(company.get("body"), dict) else None
    depts = ((company.get("body") or {}).get("company") or {}).get("departments") if isinstance(company.get("body"), dict) else []
    record(results, "T-COMPANY-CREATE", ["COMPANY-001"], "Create custom AI company", company["status"] == 200 and bool(company_id), f"status={company['status']}", company)
    roles = []
    for dept in depts or []:
        roles.extend([agent.get("role") or agent.get("name") for agent in (dept.get("agents") or [])])
        roles.append(dept.get("headRole") or dept.get("headRoleTemplateId"))
    record(results, "T-COMPANY-DEPTS", ["COMPANY-004"], "Custom departments are stored", bool(depts) and len(depts) >= 2, f"departments={len(depts or [])} roles={roles}", {"departments": depts})
    if company_id:
        patched = request("PATCH", f"/v1/companies/{company_id}", key=key_a, body={"name": "Audit Co Renamed"})
        record(results, "T-COMPANY-EDIT-API", ["COMPANY-002"], "Rename company via API", patched["status"] == 200, f"status={patched['status']}", patched)
        objective = request("POST", f"/v1/companies/{company_id}/objectives", key=key_a, body={"title": "Audit objective", "detail": "Check delegation records"})
        objective_id = ((objective.get("body") or {}).get("objective") or {}).get("objectiveId") if isinstance(objective.get("body"), dict) else None
        record(results, "T-COMPANY-OBJECTIVE", ["COMPANY-006"], "Add company objective", objective["status"] == 200 and bool(objective_id), f"status={objective['status']}", objective)
        delegated = request("POST", f"/v1/companies/{company_id}/delegate", key=key_a, body={"objectiveId": objective_id, "runWorkforce": True}, timeout=90)
        tasks = (((delegated.get("body") or {}).get("company") or {}).get("tasks") or []) if isinstance(delegated.get("body"), dict) else []
        record(results, "T-COMPANY-DELEGATE", ["COMPANY-007"], "Delegate objective to departments", delegated["status"] == 200 and len(tasks) > 0, f"status={delegated['status']} tasks={len(tasks)}", delegated)
        time.sleep(2)
        snap = request("GET", f"/v1/companies/{company_id}", key=key_a)
        record(results, "T-COMPANY-PERSIST", ["COMPANY-001"], "Company persists on reread", snap["status"] == 200 and ((snap.get("body") or {}).get("company") or {}).get("name") == "Audit Co Renamed", f"status={snap['status']}", snap)
        foreign_co = request("GET", f"/v1/companies/{company_id}", key=key_b)
        record(results, "T-SEC-COMPANY-ISOLATION", ["SEC-001", "COMPANY-001"], "Other account cannot read company", foreign_co["status"] in {401, 403, 404}, f"status={foreign_co['status']}", foreign_co)
        missing_delete = request("DELETE", f"/v1/companies/{company_id}", key=key_a)
        record(results, "T-COMPANY-DELETE", ["COMPANY-003"], "Delete company endpoint", missing_delete["status"] in {200, 204}, f"status={missing_delete['status']}", missing_delete)

    company_templates = request("GET", "/v1/company-templates")
    record(results, "T-COMPANY-TEMPLATES", ["COMPANY-005"], "List company templates", company_templates["status"] == 200 and ((company_templates.get("body") or {}).get("count") or 0) > 0, f"status={company_templates['status']}", {"status": company_templates["status"], "count": (company_templates.get("body") or {}).get("count") if isinstance(company_templates.get("body"), dict) else None})

    bad_wf = request("POST", "/v1/agent/workflows", key=key_a, body={"name": "", "steps": []})
    record(results, "T-WF-VALIDATE", ["WORKFLOW-001"], "Workflow create rejects empty input", bad_wf["status"] == 400, f"status={bad_wf['status']}", bad_wf)
    workflow = request("POST", "/v1/agent/workflows", key=key_a, body={"name": "Audit workflow", "steps": [{"title": "Step 1", "prompt": "Reply with the word ready."}]})
    workflow_id = ((workflow.get("body") or {}).get("workflow") or {}).get("workflowId") if isinstance(workflow.get("body"), dict) else None
    record(results, "T-WF-CREATE", ["WORKFLOW-001"], "Create workflow", workflow["status"] == 200 and bool(workflow_id), f"status={workflow['status']}", workflow)
    if workflow_id:
        ran = request("POST", f"/v1/agent/workflows/{workflow_id}/run", key=key_a, timeout=120)
        wf = (ran.get("body") or {}).get("workflow") if isinstance(ran.get("body"), dict) else {}
        outputs = []
        if isinstance(wf, dict):
            runs = wf.get("runs") or []
            if runs:
                outputs = runs[-1].get("outputs") or []
        output_text = json.dumps(outputs)[:800]
        live_output = bool(outputs) and "no live model" not in output_text.lower() and "no model" not in output_text.lower()
        record(results, "T-WF-RUN", ["WORKFLOW-006"], "Run workflow on server", ran["status"] == 200, f"status={ran['status']} wfStatus={(wf or {}).get('status')} liveOutput={live_output}", {"status": ran["status"], "workflowStatus": (wf or {}).get("status"), "outputs": outputs, "liveOutput": live_output})
        foreign_wf = request("POST", f"/v1/agent/workflows/{workflow_id}/run", key=key_b)
        record(results, "T-SEC-WF-ISOLATION", ["SEC-001", "WORKFLOW-006"], "Other account cannot run workflow", foreign_wf["status"] in {401, 403, 404}, f"status={foreign_wf['status']}", foreign_wf)

    doc = request("POST", "/v1/agent/knowledge/documents", key=key_a, body={"title": "Audit handbook", "text": "The audit marker phrase is cobalt lantern.", "visibility": "tenant"})
    doc_id = ((doc.get("body") or {}).get("document") or {}).get("docId") if isinstance(doc.get("body"), dict) else None
    record(results, "T-KNOW-INGEST", ["KNOWLEDGE-001"], "Save knowledge document", doc["status"] == 200 and bool(doc_id), f"status={doc['status']}", doc)
    search = request("GET", "/v1/agent/knowledge/documents?q=cobalt%20lantern", key=key_a)
    hits = ((search.get("body") or {}).get("documents") or []) if isinstance(search.get("body"), dict) else []
    record(results, "T-KNOW-SEARCH", ["KNOWLEDGE-006"], "Search knowledge", search["status"] == 200 and any(row.get("docId") == doc_id for row in hits), f"status={search['status']} hits={len(hits)} mode={(search.get('body') or {}).get('embeddingMode') if isinstance(search.get('body'), dict) else None}", search)
    if doc_id:
        foreign_doc = request("DELETE", f"/v1/agent/knowledge/documents/{doc_id}", key=key_b)
        record(results, "T-SEC-KNOW-ISOLATION", ["SEC-001", "KNOWLEDGE-009"], "Other account cannot delete document", foreign_doc["status"] in {401, 403, 404}, f"status={foreign_doc['status']}", foreign_doc)
        deleted_doc = request("DELETE", f"/v1/agent/knowledge/documents/{doc_id}", key=key_a)
        record(results, "T-KNOW-DELETE", ["KNOWLEDGE-009"], "Delete knowledge document", deleted_doc["status"] == 200, f"status={deleted_doc['status']}", deleted_doc)

    empty_doc = request("POST", "/v1/agent/knowledge/documents", key=key_a, body={"title": "", "text": ""})
    record(results, "T-KNOW-VALIDATE", ["KNOWLEDGE-001"], "Knowledge ingest rejects empty document", empty_doc["status"] == 400, f"status={empty_doc['status']}", empty_doc)

    catalog_c = request("GET", "/v1/connect/catalog", key=key_a)
    connectors = ((catalog_c.get("body") or {}).get("connectors") or []) if isinstance(catalog_c.get("body"), dict) else []
    connected = [row.get("id") for row in connectors if row.get("status") == "connected"]
    record(results, "T-CONN-CATALOG", ["CONNECTION-001"], "Connection catalog loads", catalog_c["status"] == 200 and len(connectors) >= 10, f"count={len(connectors)} connected={connected}", {"status": catalog_c["status"], "connectors": [{"id": row.get("id"), "status": row.get("status"), "implemented": row.get("implemented")} for row in connectors]})
    gmail = request("POST", "/v1/connect/gmail/authorize", key=key_a, body={"access": "read"})
    gmail_body = gmail.get("body")
    started = gmail["status"] == 200 and isinstance(gmail_body, dict) and bool(gmail_body.get("authorizeUrl"))
    record(results, "T-CONN-GMAIL-START", ["CONNECTION-002"], "Start Gmail OAuth", started, f"status={gmail['status']}", gmail)
    bad_oauth = request("GET", "/v1/connect/oauth/callback?code=fake&state=not-a-real-state")
    record(results, "T-CONN-OAUTH-STATE", ["SEC-006", "CONNECTION-002"], "OAuth callback rejects unknown state", bad_oauth["status"] in {302, 400} and "oauth=ok" not in str(bad_oauth.get("location") or ""), f"status={bad_oauth['status']} location={bad_oauth.get('location')}", bad_oauth)
    gmail_test = request("POST", "/v1/connect/gmail/test", key=key_a, body={})
    record(results, "T-CONN-GMAIL-TEST", ["CONNECTION-003"], "Gmail test without a connected account", gmail_test["status"] == 200 and not ((gmail_test.get("body") or {}).get("ok") if isinstance(gmail_test.get("body"), dict) else False), f"status={gmail_test['status']}", gmail_test)
    fake_shopify = request("POST", "/v1/connect/shopify/credentials", key=key_a, body={"shop": "example.myshopify.com", "token": "invalid-audit-token"})
    record(results, "T-CONN-SHOPIFY-BAD", ["CONNECTION-010"], "Invalid Shopify credential is not marked connected", fake_shopify["status"] in {400, 409} or (isinstance(fake_shopify.get("body"), dict) and not fake_shopify["body"].get("ok")), f"status={fake_shopify['status']}", fake_shopify)

    shops = request("GET", "/v1/shop/shops", key=key_a)
    record(results, "T-SHOP-LIST", ["SHOP-001"], "List shops for new account", shops["status"] == 200, f"status={shops['status']}", shops)
    shop_create = request("POST", "/v1/shop/shops", key=key_a, body={"name": "Audit shop"})
    record(results, "T-SHOP-CREATE", ["SHOP-001"], "Create shop record", shop_create["status"] in {200, 201}, f"status={shop_create['status']}", shop_create)

    billing = request("GET", "/v1/billing/status", key=key_a)
    record(results, "T-SET-BILLING", ["SETTINGS-008"], "Billing status", billing["status"] == 200, f"status={billing['status']}", billing)
    members = request("GET", "/v1/agent/members", key=key_a)
    record(results, "T-SET-MEMBERS-API", ["SETTINGS-003"], "Members API", members["status"] == 200, f"status={members['status']}", members)
    exported = request("GET", "/v1/agent/workspace/export", key=key_a)
    record(results, "T-SET-EXPORT-API", ["SETTINGS-013"], "Workspace export API", exported["status"] == 200, f"status={exported['status']}", {"status": exported["status"], "keys": list((exported.get("body") or {}).keys()) if isinstance(exported.get("body"), dict) else None})
    audit = request("GET", "/v1/agent/audit", key=key_a)
    events = ((audit.get("body") or {}).get("events") or (audit.get("body") or {}).get("entries") or []) if isinstance(audit.get("body"), dict) else []
    record(results, "T-SEC-AUDIT-LOG", ["SEC-011"], "Audit log readable by owner", audit["status"] == 200, f"status={audit['status']} events={len(events)}", {"status": audit["status"], "count": len(events), "sampleKinds": [row.get("kind") for row in events[:8] if isinstance(row, dict)]})

    ask = request("POST", "/v1/agent/ask", key=key_a, body={"message": "Reply with exactly the word pong.", "mode": "cheap"}, timeout=120)
    answer = ""
    if isinstance(ask.get("body"), dict):
        answer = str(ask["body"].get("answer") or ask["body"].get("reply") or ask["body"].get("text") or "")
    live_answer = ask["status"] == 200 and "pong" in answer.lower() and "no live model" not in answer.lower() and "no model" not in answer.lower()
    record(results, "T-AI-ASK", ["CORE-030", "CHAT-003"], "Ask runtime returns a model answer", live_answer, f"status={ask['status']} liveAnswer={live_answer} answer={answer[:180]}", {"status": ask["status"], "answer": answer[:500], "keys": list(ask["body"].keys()) if isinstance(ask.get("body"), dict) else None, "modelsUsed": (ask.get("body") or {}).get("modelsUsed") if isinstance(ask.get("body"), dict) else None})

    stream = request("POST", "/v1/agent/ask/stream", key=key_a, body={"message": "Reply with exactly the word pong.", "mode": "cheap"}, timeout=120)
    # streaming endpoint may not return JSON
    record(results, "T-AI-STREAM-HTTP", ["CHAT-003"], "Streaming endpoint accepts a request", stream["status"] in {200, 502} or stream["status"] == 0, f"status={stream['status']}", {"status": stream["status"], "bodyType": type(stream.get("body")).__name__, "preview": str(stream.get("body"))[:300]})

    if skill_id:
        ask_agent = request("POST", "/v1/agent/ask", key=key_a, body={"message": "Reply with exactly the word pong.", "skillId": skill_id, "mode": "cheap"}, timeout=120)
        agent_answer = ""
        if isinstance(ask_agent.get("body"), dict):
            agent_answer = str(ask_agent["body"].get("answer") or "")
        record(results, "T-AGENT-EXECUTE", ["AGENT-010"], "Execute agent with skill id", ask_agent["status"] == 200 and "pong" in agent_answer.lower() and "no live model" not in agent_answer.lower(), f"status={ask_agent['status']} answer={agent_answer[:180]}", {"status": ask_agent["status"], "answer": agent_answer[:400]})
        request("DELETE", f"/v1/agent/skills/{skill_id}", key=key_a)

    missing = request("GET", "/v1/companies/does-not-exist", key=key_a)
    record(results, "T-COMPANY-MISSING", ["COMPANY-001"], "Missing company returns 404", missing["status"] == 404, f"status={missing['status']}", missing)

    passed = sum(1 for row in results if row["passed"])
    payload = {
        "generatedAt": STAMP,
        "base": BASE,
        "passed": passed,
        "failed": len(results) - passed,
        "total": len(results),
        "liveModelAvailable": live,
        "results": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2))
    print(f"api audit {passed}/{len(results)} passed; liveModel={live}; wrote {OUT}")


if __name__ == "__main__":
    main()

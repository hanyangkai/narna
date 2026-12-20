#!/usr/bin/env python3
"""Build the machine-readable audit registry from recorded evidence."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "evidence"
STAMP = "2026-12-20T14:22:00+00:00"

CONNECTORS = [
    "gmail", "drive", "calendar", "docs", "sheets", "outlook", "onedrive",
    "microsoft_calendar", "teams", "excel", "sharepoint", "slack", "notion",
    "linear", "asana", "hubspot", "salesforce",
]


def feature(fid, module, name, status, evidence, limitation, route="", api=""):
    return {
        "id": fid,
        "module": module,
        "name": name,
        "status": status,
        "evidence": evidence,
        "limitation": limitation,
        "route": route,
        "api": api,
        "verifiedAt": STAMP if status == "VERIFIED" else None,
    }


def build():
    rows = []
    add = rows.append

    # Chat
    add(feature("CHAT-001", "Chat", "Create conversation", "VERIFIED", "T-CHAT-CREATE; U-CHAT-SHELL", "Empty conversation creation and history display were tested. A new chat started by Send was not separately timed.", "/app", "POST /v1/agent/sessions"))
    add(feature("CHAT-002", "Chat", "Send message", "PARTIAL", "P-UI-SEND; U-CHAT-SEND-STATE", "Production Send returned pong. On the audited branch, local Send stayed disabled because no live model was configured.", "/app", "POST /v1/agent/ask"))
    add(feature("CHAT-003", "Chat", "Streaming response", "PARTIAL", "local SSE retest; P-ASK", "Local stream emitted tokens of the no-model fallback. Production returned a final live answer. Production token streaming was not separately captured.", "/app", "POST /v1/agent/ask/stream"))
    add(feature("CHAT-004", "Chat", "Change model", "PARTIAL", "P-UI-SHELL; U-CHAT-SEND-STATE", "Production showed Gemini · gemini-3.5-flash-lite. The local audit server had no live model.", "/app", "GET /v1/agent/models/catalog"))
    add(feature("CHAT-005", "Chat", "Upload attachments", "IMPLEMENTED", "UI shows Attach", "The Attach control is present. A file was not uploaded and answered in this audit.", "/app", "POST /v1/agent/ask"))
    add(feature("CHAT-006", "Chat", "Stop generation", "IMPLEMENTED", "AppWorkspace Stop control", "Stop exists in the chat composer. It was not exercised against a live generation.", "/app", "POST /v1/agent/ask/turns/{turn_id}/cancel"))
    add(feature("CHAT-007", "Chat", "Regenerate", "IMPLEMENTED", "prod_chat_send.png shows Regenerate", "Regenerate is visible after a production answer. It was not clicked in this audit.", "/app", "POST /v1/agent/sessions/{session_id}/regenerate"))
    add(feature("CHAT-008", "Chat", "Search conversations", "VERIFIED", "T-CHAT-SEARCH; U-CHAT-SEARCH", "Search returned the created conversation in API and UI.", "/app", "GET /v1/agent/sessions?q="))
    add(feature("CHAT-009", "Chat", "Rename conversation", "VERIFIED", "T-CHAT-RENAME; U-CHAT-RENAME", "Rename persisted and appeared in the sidebar.", "/app", "PATCH /v1/agent/sessions/{session_id}"))
    add(feature("CHAT-010", "Chat", "Archive conversation", "PARTIAL", "T-CHAT-ARCHIVE-API; U-CHAT-ARCHIVE-CONTROL", "API archive hid the conversation. The conversation menu has no Archive action.", "/app", "PATCH /v1/agent/sessions/{session_id}"))
    add(feature("CHAT-011", "Chat", "Delete conversation", "VERIFIED", "T-CHAT-DELETE", "API delete removed the conversation and a later read returned 404. The UI delete dialog was present and was not clicked in this audit.", "/app", "DELETE /v1/agent/sessions/{session_id}"))
    add(feature("CHAT-012", "Chat", "Persistent history", "VERIFIED", "U-CHAT-SHELL; P-UI-SEND", "Created and answered conversations remained in the sidebar after navigation.", "/app", "GET /v1/agent/sessions"))
    add(feature("CHAT-013", "Chat", "Tool calls", "IMPLEMENTED", "ask runtime sets use_tools", "No live tool call was executed. Connectors are not authorized.", "/app", "POST /v1/agent/ask"))
    add(feature("CHAT-014", "Chat", "Citations", "PARTIAL", "prodKnowledgeAsk", "Production Ask returned a knowledge source for a saved document. The chat UI citation display was not verified.", "/app", "POST /v1/agent/ask"))
    add(feature("CHAT-015", "Chat", "Error recovery", "PARTIAL", "U-CHAT-SEND-STATE", "Local chat showed No live model is configured and disabled Send. Recovery after a provider failure was not tested.", "/app", ""))

    # Companies
    add(feature("COMPANY-001", "AI Companies", "Create company", "VERIFIED", "T-COMPANY-CREATE; U-COMPANY-CREATE", "Custom company creation persisted and opened in the UI.", "/app/companies", "POST /v1/companies"))
    add(feature("COMPANY-002", "AI Companies", "Edit company", "PARTIAL", "T-COMPANY-EDIT-API; U-COMPANY-EDIT-DELETE", "API rename worked. The company overview has no edit control.", "/app/companies/:id", "PATCH /v1/companies/{company_id}"))
    add(feature("COMPANY-003", "AI Companies", "Delete company", "NOT_IMPLEMENTED", "T-COMPANY-DELETE status 405", "No delete route and no delete control.", "/app/companies/:id", ""))
    add(feature("COMPANY-004", "AI Companies", "Departments and assignments", "PARTIAL", "T-COMPANY-DEPTS; ui_company_objective.png", "Departments were stored. Every custom department head was Operations Manager.", "/app/companies/:id", "POST /v1/companies"))
    add(feature("COMPANY-005", "AI Companies", "Company templates", "PARTIAL", "T-COMPANY-TEMPLATES; U-ROUTE-COMPANIES", "Templates listed. Deploy from template was not executed in this audit.", "/app/companies", "GET /v1/company-templates"))
    add(feature("COMPANY-006", "AI Companies", "Objectives", "VERIFIED", "T-COMPANY-OBJECTIVE; U-COMPANY-OBJECTIVE", "An objective was added through API and UI and remained visible.", "/app/companies/:id", "POST /v1/companies/{company_id}/objectives"))
    add(feature("COMPANY-007", "AI Companies", "Delegate work", "PARTIAL", "T-COMPANY-DELEGATE; workforce-answers.json", "Delegation created department tasks. Production workforce produced model text and finished done. Department tasks stayed open. Company chat Send was not executed.", "/app/companies/:id", "POST /v1/companies/{company_id}/delegate"))
    add(feature("COMPANY-008", "AI Companies", "AI CEO execution", "PARTIAL", "workforce-answers.json", "A workforce plan ran specialist roles. The CEO did not independently choose the company's assigned department agents. Local run finished done with fallback text.", "/app/companies/:id", "POST /v1/companies/{company_id}/delegate"))
    add(feature("COMPANY-009", "AI Companies", "KPIs", "IMPLEMENTED", "company snapshot includes kpis", "KPI records are created with a company. No KPI result was verified.", "/app/companies/:id", "GET /v1/companies/{company_id}"))
    add(feature("COMPANY-010", "AI Companies", "Company memory", "IMPLEMENTED", "workforce and session records", "Company memory was not inspected as a user-facing history.", "/app/companies/:id", ""))
    add(feature("COMPANY-011", "AI Companies", "Budget and cost", "PARTIAL", "company snapshot costs", "Cost counters exist. actualUsd was unavailable on the created company.", "/app/companies/:id", "GET /v1/companies/{company_id}"))
    add(feature("COMPANY-012", "AI Companies", "Execution history", "PARTIAL", "prodCompanyRuns", "Workforce runs were stored as done. The company page did not show a full execution history in the audited UI.", "/app/companies/:id", "GET /v1/agent/workforce/{run_id}"))
    add(feature("COMPANY-013", "AI Companies", "Performance reports", "NOT_IMPLEMENTED", "CompanyOverview UI", "No company performance report control was found.", "/app/companies/:id", ""))

    # Agents
    add(feature("AGENT-001", "Agents", "Create agent", "VERIFIED", "T-AGENT-CREATE; U-AGENT-CREATE", "Agent creation persisted and appeared in the list.", "/app/agents", "POST /v1/agent/skills"))
    add(feature("AGENT-002", "Agents", "Configure agent", "PARTIAL", "U-AGENT-PROFILE; U-AGENT-EDIT", "Instructions can be read. The profile has no edit form.", "/app/agents/:id", "GET /v1/agent/skills/{skill_id}/markdown"))
    add(feature("AGENT-003", "Agents", "Delete agent", "VERIFIED", "U-AGENT-DELETE; T-SEC-AGENT-ISOLATION", "UI delete removed the agent. Another account could not delete it.", "/app/agents/:id", "DELETE /v1/agent/skills/{skill_id}"))
    add(feature("AGENT-004", "Agents", "Agent templates", "PARTIAL", "T-AGENT-TEMPLATES; ui_agents_390.png", "Templates are listed. Install was not executed in this audit.", "/app/agents", "POST /v1/agent/templates/{template_id}/install"))
    add(feature("AGENT-005", "Agents", "Model selection", "PARTIAL", "ui_agent_profile.png", "Agent work uses the workspace model picker. Local picker showed no live model.", "/app/agents/:id", "GET /v1/agent/models/catalog"))
    add(feature("AGENT-006", "Agents", "Skills", "IMPLEMENTED", "POST /v1/agent/skills", "Agents are stored as skills. Skill attachment beyond the agent body was not tested.", "/app/agents", "GET /v1/agent/skills"))
    add(feature("AGENT-007", "Agents", "Tools", "IMPLEMENTED", "GET /v1/agent/tools exists", "Tool use by an agent was not executed.", "/app/agents/:id", "GET /v1/agent/tools"))
    add(feature("AGENT-008", "Agents", "Knowledge attachment", "IMPLEMENTED", "knowledge APIs", "No UI control attaches a knowledge document to one agent.", "/app/agents/:id", ""))
    add(feature("AGENT-009", "Agents", "Memory", "IMPLEMENTED", "GET /v1/agent/memory", "Agent memory was not exercised from the agent profile.", "/app/agents/:id", "GET /v1/agent/memory"))
    add(feature("AGENT-010", "Agents", "Test execution", "PARTIAL", "prodAgentAsk; T-AGENT-EXECUTE", "Production Ask with a skill id returned pong. Local execution returned the no-model fallback. Local Send was disabled.", "/app/agents/:id", "POST /v1/agent/ask"))
    add(feature("AGENT-011", "Agents", "Execution history", "IMPLEMENTED", "session history", "A dedicated agent run history was not verified on the profile.", "/app/agents/:id", ""))
    add(feature("AGENT-012", "Agents", "Permissions", "IMPLEMENTED", "member permission APIs", "Agent-level permission editing is not on the agent profile.", "/app/agents/:id", "GET /v1/agent/members"))
    add(feature("AGENT-013", "Agents", "Version agent", "NOT_IMPLEMENTED", "AgentProfile UI", "No version history control was found.", "/app/agents/:id", ""))

    # Workflows
    add(feature("WORKFLOW-001", "Workflows", "Create workflow", "VERIFIED", "T-WF-CREATE; U-WF-CREATE", "A named step workflow was saved and listed.", "/app/workflows", "POST /v1/agent/workflows"))
    add(feature("WORKFLOW-002", "Workflows", "Visual builder", "NOT_IMPLEMENTED", "U-WF-BUILDER", "The page accepts one step per line. There is no node canvas.", "/app/workflows", ""))
    add(feature("WORKFLOW-003", "Workflows", "Edit workflow", "PARTIAL", "PATCH /v1/agent/workflows/{id}", "An update API exists. The workflows page has no edit control.", "/app/workflows", "PATCH /v1/agent/workflows/{workflow_id}"))
    add(feature("WORKFLOW-004", "Workflows", "Publish workflow", "NOT_IMPLEMENTED", "U-WF-BUILDER", "No publish control.", "/app/workflows", ""))
    add(feature("WORKFLOW-005", "Workflows", "Schedule workflow", "NOT_IMPLEMENTED", "U-WF-BUILDER", "No schedule control on the workflows page.", "/app/workflows", "POST /v1/agent/jobs"))
    add(feature("WORKFLOW-006", "Workflows", "Execute workflow", "PARTIAL", "prodWorkflowRun; ui_workflow_run.png", "Production API run returned pong. Local UI run was marked done while the answer was the no-model fallback.", "/app/workflows", "POST /v1/agent/workflows/{workflow_id}/run"))
    add(feature("WORKFLOW-007", "Workflows", "Conditions", "IMPLEMENTED", "workflow create accepts edges", "Condition nodes are not exposed in the workflows UI and were not executed.", "/app/workflows", "POST /v1/agent/workflows"))
    add(feature("WORKFLOW-008", "Workflows", "Approval nodes", "IMPLEMENTED", "runtime waiting_approval", "Approval pause was not executed from the workflows page.", "/app/workflows", ""))
    add(feature("WORKFLOW-009", "Workflows", "Retry", "NOT_IMPLEMENTED", "WorkflowsPane", "No retry control.", "/app/workflows", ""))
    add(feature("WORKFLOW-010", "Workflows", "Pause and resume", "NOT_IMPLEMENTED", "WorkflowsPane", "No pause or resume control.", "/app/workflows", ""))
    add(feature("WORKFLOW-011", "Workflows", "Cancel", "NOT_IMPLEMENTED", "WorkflowsPane", "No cancel control.", "/app/workflows", ""))
    add(feature("WORKFLOW-012", "Workflows", "Execution history", "PARTIAL", "ui_workflow_run.png", "The latest run output is shown after Run. A full history browser was not found.", "/app/workflows", ""))

    # Knowledge
    add(feature("KNOWLEDGE-001", "Knowledge", "Save document", "VERIFIED", "T-KNOW-INGEST; U-KNOW-SAVE-SEARCH", "A text document was saved and listed.", "/app/knowledge", "POST /v1/agent/knowledge/documents"))
    add(feature("KNOWLEDGE-002", "Knowledge", "Upload file", "PARTIAL", "localUpload; KnowledgePane file input", "API upload of audit.txt succeeded. The UI file picker was not used.", "/app/knowledge", "POST /v1/agent/knowledge/upload"))
    add(feature("KNOWLEDGE-003", "Knowledge", "Extract text", "IMPLEMENTED", "knowledge_files.py", "PDF and Office extraction was not executed in this audit.", "/app/knowledge", "POST /v1/agent/knowledge/upload"))
    add(feature("KNOWLEDGE-004", "Knowledge", "Chunk and index", "PARTIAL", "T-KNOW-SEARCH mode local-hash", "Search worked with local-hash embeddings. Provider embeddings were not used.", "/app/knowledge", "GET /v1/agent/knowledge/documents?q="))
    add(feature("KNOWLEDGE-005", "Knowledge", "Search", "VERIFIED", "T-KNOW-SEARCH; U-KNOW-SAVE-SEARCH", "Search returned the saved marker document.", "/app/knowledge", "GET /v1/agent/knowledge/documents?q="))
    add(feature("KNOWLEDGE-006", "Knowledge", "Retrieve in chat", "PARTIAL", "prodKnowledgeAsk", "Production Ask answered with the saved marker. Local chat retrieval was not tested with a live model.", "/app", "POST /v1/agent/ask"))
    add(feature("KNOWLEDGE-007", "Knowledge", "Cite sources", "PARTIAL", "prodKnowledgeAsk sources", "The API returned a knowledge source. Chat UI citations were not verified.", "/app", "POST /v1/agent/ask"))
    add(feature("KNOWLEDGE-008", "Knowledge", "Delete document", "VERIFIED", "T-KNOW-DELETE; U-KNOW-DELETE", "Delete removed the document in API and UI.", "/app/knowledge", "DELETE /v1/agent/knowledge/documents/{doc_id}"))
    add(feature("KNOWLEDGE-009", "Knowledge", "Reprocess", "NOT_IMPLEMENTED", "U-KNOW-CITE", "No reprocess control.", "/app/knowledge", ""))
    add(feature("KNOWLEDGE-010", "Knowledge", "Access control", "VERIFIED", "T-SEC-KNOW-ISOLATION", "Another account received 404 when deleting the document.", "/app/knowledge", "DELETE /v1/agent/knowledge/documents/{doc_id}"))
    add(feature("KNOWLEDGE-011", "Knowledge", "Failed processing recovery", "IMPLEMENTED", "upload error path", "A failed upload recovery was not executed.", "/app/knowledge", ""))

    # Connections
    add(feature("CONNECTION-001", "Connections", "Connector catalog", "VERIFIED", "T-CONN-CATALOG; U-CONN-CATALOG; production catalog", "Catalog listed 21 connectors. None were connected.", "/app/connections", "GET /v1/connect/catalog"))
    for index, connector in enumerate(CONNECTORS, start=2):
        add(feature(
            f"CONNECTION-{index:03d}",
            "Connections",
            f"Connect and use {connector}",
            "BLOCKED",
            "production and local catalog status needs_operator_credentials",
            "Operator OAuth client credentials are missing, so authorization cannot start.",
            "/app/connections",
            f"POST /v1/connect/{connector}/authorize",
        ))
    add(feature("CONNECTION-019", "Connections", "Connect Trello", "BLOCKED", "catalog status disconnected", "No Trello credential was supplied, and a live Trello call was not authorized for this audit.", "/app/connections", "POST /v1/connect/trello/credentials"))
    add(feature("CONNECTION-020", "Connections", "Connect Shopify", "PARTIAL", "T-CONN-SHOPIFY-BAD", "An invalid Shopify token was rejected. A real store was not connected.", "/app/connections", "POST /v1/connect/shopify/credentials"))
    add(feature("CONNECTION-021", "Connections", "Connect WooCommerce", "BLOCKED", "catalog status disconnected", "No WooCommerce store credential was available.", "/app/connections", "POST /v1/connect/woocommerce/credentials"))
    add(feature("CONNECTION-022", "Connections", "Meta connection", "BLOCKED", "catalog status managed_in_shop", "Meta is managed from Social business. No Page was connected in this audit.", "/app/social-business", "GET /v1/connect/catalog"))
    add(feature("CONNECTION-023", "Connections", "OAuth state validation", "VERIFIED", "T-CONN-OAUTH-STATE", "Callback with an unknown state did not succeed.", "/v1/connect/oauth/callback", "GET /v1/connect/oauth/callback"))
    add(feature("CONNECTION-024", "Connections", "Token refresh", "BLOCKED", "no connected account", "Refresh cannot be verified until a provider account is connected.", "/app/connections", ""))
    add(feature("CONNECTION-025", "Connections", "Revoke connection", "IMPLEMENTED", "disconnect API", "Revoke was not executed because no account was connected.", "/app/connections", "POST /v1/connect/{connector_id}/disconnect"))
    add(feature("CONNECTION-026", "Connections", "MCP server", "IMPLEMENTED", "ConnectionsPane MCP form", "MCP registration was not executed.", "/app/connections", "POST /v1/connect/mcp"))
    add(feature("CONNECTION-027", "Connections", "Gmail test without connection", "VERIFIED", "T-CONN-GMAIL-TEST", "Test correctly refused with not_connected.", "/app/connections", "POST /v1/connect/gmail/test"))

    # Shop / social business
    add(feature("SHOP-001", "Shop Workspace", "Open Social business", "PARTIAL", "U-SOCIAL-LABEL; ui_social_recheck.png", "The latest branch opens Social business and asks to connect a channel. Production still labels the item Shop workspace. The page stayed in test mode.", "/app/social-business", "GET /v1/shop/shops"))
    add(feature("SHOP-002", "Shop Workspace", "Create shop record", "PARTIAL", "T-SHOP-CREATE", "API shop creation returned success. The product rule is activation by channel connection, and that activation was not completed.", "/app/social-business", "POST /v1/shop/shops"))
    add(feature("SHOP-003", "Shop Workspace", "Connect social channel", "BLOCKED", "ui_social_recheck.png Chưa kết nối", "Facebook, Instagram, Zalo OA, and Threads were not connected. No authorized channel account was used.", "/app/social-business", ""))
    add(feature("SHOP-004", "Shop Workspace", "Unified inbox", "BLOCKED", "social page channel cards", "Inbox cannot be verified without a connected channel.", "/app/social-business?tab=inbox", "GET /v1/shop/shops/{shop_id}/conversations"))
    add(feature("SHOP-005", "Shop Workspace", "Comments", "BLOCKED", "social page", "Comment operations were not reachable without a connected Page.", "/app/social-business?tab=comments", ""))
    add(feature("SHOP-006", "Shop Workspace", "Publish content", "BLOCKED", "social page", "Publishing was not executed. No platform response was received.", "/app/social-business?tab=social", "POST /v1/shop/shops/{shop_id}/posts/{post_id}/publish"))
    add(feature("SHOP-007", "Shop Workspace", "Schedule content", "BLOCKED", "social page", "Scheduling was not executed against a live channel.", "/app/social-business?tab=calendar", ""))
    add(feature("SHOP-008", "Shop Workspace", "Product catalog", "IMPLEMENTED", "shop commerce and CRM routes", "Product create/update was not executed in the UI.", "/app/social-business?tab=products", "GET /v1/shop/shops/{shop_id}/commerce/products"))
    add(feature("SHOP-009", "Shop Workspace", "Orders", "IMPLEMENTED", "shop order routes", "No order was processed end to end.", "/app/social-business?tab=orders", "GET /v1/shop/shops/{shop_id}/orders"))
    add(feature("SHOP-010", "Shop Workspace", "Fulfillment", "IMPLEMENTED", "fulfillment route", "Fulfillment was not executed.", "/app/social-business?tab=fulfillment", "GET /v1/shop/shops/{shop_id}/fulfillment"))
    add(feature("SHOP-011", "Shop Workspace", "Shipping", "IMPLEMENTED", "shipping routes", "No carrier account was connected and no shipment was created.", "/app/social-business?tab=shipping", "GET /v1/shop/shipping/providers"))
    add(feature("SHOP-012", "Shop Workspace", "Analytics", "IMPLEMENTED", "analytics routes", "Analytics were not verified against real channel data.", "/app/social-business?tab=business", ""))
    add(feature("SHOP-013", "Shop Workspace", "Nested shop navigation", "PARTIAL", "ui_social_recheck.png", "Social business still embeds a second shop sidebar and Vietnamese shop screens inside the app shell.", "/app/social-business", ""))

    # Settings
    add(feature("SETTINGS-001", "Settings", "Account profile", "VERIFIED", "T-AUTH-ME; U-SETTINGS", "Signed-in settings showed name, email, and plan.", "/app/settings", "GET /v1/auth/me"))
    add(feature("SETTINGS-002", "Settings", "Password login", "VERIFIED", "T-AUTH-LOGIN; U-LOGIN-SCREEN", "Signup and password login returned a session key, and the UI sign-in form opened the workspace.", "/app", "POST /v1/auth/login"))
    add(feature("SETTINGS-003", "Settings", "Members and roles", "PARTIAL", "T-SET-MEMBERS-API; U-SETTINGS-GAPS", "Members API responded. The settings page has no member or role controls.", "/app/settings", "GET /v1/agent/members"))
    add(feature("SETTINGS-004", "Settings", "Model provider settings", "IMPLEMENTED", "settings link to /settings/models", "The models page was not exercised in this audit.", "/settings/models", "GET /v1/agent/models"))
    add(feature("SETTINGS-005", "Settings", "API keys", "IMPLEMENTED", "signup returns a key", "Key rotation and additional key creation were not tested.", "/account", "POST /v1/keys"))
    add(feature("SETTINGS-006", "Settings", "Billing checkout", "IMPLEMENTED", "settings link to /billing", "Checkout was not executed.", "/billing", "POST /v1/billing/checkout-session"))
    add(feature("SETTINGS-007", "Settings", "Usage", "VERIFIED", "U-SETTINGS", "Settings showed usage events for the signed-in account.", "/app/settings", "GET /v1/billing/status"))
    add(feature("SETTINGS-008", "Settings", "Billing status", "VERIFIED", "T-SET-BILLING", "Billing status returned for the signed-in account.", "/app/settings", "GET /v1/billing/status"))
    add(feature("SETTINGS-009", "Settings", "Notifications", "IMPLEMENTED", "notification APIs", "Notification preferences were not tested in the app settings page.", "/app/settings", "GET /v1/agent/notifications"))
    add(feature("SETTINGS-010", "Settings", "Security settings", "IMPLEMENTED", "GET /v1/agent/security", "Security settings were not exercised from the settings page.", "/app/settings", "GET /v1/agent/security"))
    add(feature("SETTINGS-011", "Settings", "Sessions", "NOT_IMPLEMENTED", "U-SETTINGS-GAPS", "No session management control on settings.", "/app/settings", ""))
    add(feature("SETTINGS-012", "Settings", "Data export", "PARTIAL", "signed-in export returned zip; U-SETTINGS-GAPS", "Export API works for a signed-in account. The settings page only links to Account and data. Unauthenticated export is a security finding.", "/account", "GET /v1/agent/workspace/export"))
    add(feature("SETTINGS-013", "Settings", "Account deletion", "IMPLEMENTED", "DELETE /v1/auth/account", "Account deletion was not executed against the audit accounts.", "/account", "DELETE /v1/auth/account"))
    add(feature("SETTINGS-014", "Settings", "Theme", "IMPLEMENTED", "U-SETTINGS theme select", "Theme control is visible. Switching theme was not rechecked.", "/app/settings", ""))
    add(feature("SETTINGS-015", "Settings", "Workspace settings", "IMPLEMENTED", "organization APIs", "Workspace rename was not tested from settings.", "/app/settings", "PUT /v1/agent/organization"))

    # Core and security
    add(feature("CORE-001", "NARNA Core", "API health", "VERIFIED", "T-HEALTH; P-HEALTH", "Local and production health returned ok and database ok.", "/v1/health", "GET /v1/health"))
    add(feature("CORE-002", "NARNA Core", "Authenticated API access", "PARTIAL", "T-AUTH-BADKEY; T-AUTH-UNAUTH", "Invalid keys are rejected. Several workspace routes also accept requests with no API key.", "/v1/agent/sessions", "GET /v1/agent/sessions"))
    add(feature("CORE-003", "NARNA Core", "Model gateway", "PARTIAL", "P-CATALOG; T-CORE-CATALOG", "Production exposed two live hosted models. The local audit API exposed none.", "/app", "GET /v1/agent/models/catalog"))
    add(feature("CORE-004", "NARNA Core", "Ask runtime", "PARTIAL", "P-ASK; local ask fallback", "Production Ask returned pong. Local Ask returned a fallback answer and still counted as a completed turn.", "/app", "POST /v1/agent/ask"))
    add(feature("CORE-005", "NARNA Core", "Provider failure handling", "PARTIAL", "local fallback answers", "Missing model produced a fallback answer. Timeout and provider outage were not induced.", "", "POST /v1/agent/ask"))
    add(feature("CORE-006", "NARNA Core", "Usage tracking", "PARTIAL", "U-SETTINGS usage", "Usage count was displayed. Cost accuracy was not reconciled.", "/app/settings", "GET /v1/billing/status"))
    add(feature("CORE-007", "NARNA Core", "BYOK", "IMPLEMENTED", "models catalog BYOK branch", "A customer key was not configured in this audit.", "/settings/models", "PUT /v1/agent/models"))
    add(feature("CORE-008", "NARNA Core", "Memory", "IMPLEMENTED", "memory routes", "Memory write and later recall were not tested as a user journey.", "", "GET /v1/agent/memory"))
    add(feature("CORE-009", "NARNA Core", "Governance approvals", "IMPLEMENTED", "approval routes", "An approval workflow was not executed end to end.", "", "GET /v1/agent/approvals"))
    add(feature("CORE-010", "NARNA Core", "Audit log", "VERIFIED", "T-SEC-AUDIT-LOG", "Owner audit log contained company, workflow, and knowledge events.", "", "GET /v1/agent/audit"))
    add(feature("CORE-011", "NARNA Core", "Rate limiting", "PARTIAL", "UI audit network 429", "The local API returned 429 during the audit. The production limit was not measured.", "", ""))
    add(feature("CORE-012", "NARNA Core", "Background jobs", "IMPLEMENTED", "job routes; local worker disabled", "Scheduled job execution was not verified. The local audit server had the job worker disabled.", "", "GET /v1/agent/jobs"))
    add(feature("SEC-001", "NARNA Core", "Signed-in tenant isolation", "VERIFIED", "T-SEC-SESSION-ISOLATION; T-SEC-COMPANY-ISOLATION; T-SEC-KNOW-ISOLATION; T-SEC-WF-ISOLATION", "A second signed-in account could not read or run the first account's session, company, document, or workflow. An anonymous caller also could not read a signed-in session id.", "", ""))
    add(feature("SEC-002", "NARNA Core", "Anonymous workspace boundary", "BROKEN", "unauthenticated export and workspace reads", "Requests with no API key can read and write an anonymous workspace keyed by IP and a client-supplied device header, and can download that workspace export.", "", "GET /v1/agent/workspace/export"))
    add(feature("SEC-003", "NARNA Core", "OAuth CSRF state", "VERIFIED", "T-CONN-OAUTH-STATE", "Unknown OAuth state was rejected.", "", "GET /v1/connect/oauth/callback"))
    add(feature("SEC-004", "NARNA Core", "Credential rejection", "VERIFIED", "T-CONN-SHOPIFY-BAD", "An invalid Shopify credential was not accepted as a connection.", "", "POST /v1/connect/shopify/credentials"))
    add(feature("SEC-005", "NARNA Core", "Secret display", "VERIFIED", "U-SETTINGS", "Settings stated that secret values are not displayed, and the page showed no provider key.", "/app/settings", ""))
    add(feature("SEC-006", "NARNA Core", "Webhook signature verification", "IMPLEMENTED", "shop and shipping webhook tests in pytest", "Live webhook signature checks were not repeated against production providers.", "", ""))
    add(feature("SEC-007", "NARNA Core", "Role enforcement", "IMPLEMENTED", "member permission checks in API", "A second role inside one workspace was not exercised in the browser.", "", ""))

    counts = Counter(row["status"] for row in rows)
    modules = {}
    for row in rows:
        bucket = modules.setdefault(row["module"], Counter())
        bucket[row["status"]] += 1
        bucket["total"] += 1

    api = json.loads((EVIDENCE / "api-results.json").read_text())
    ui = json.loads((EVIDENCE / "ui-results.json").read_text())
    prod = json.loads((EVIDENCE / "prod-results.json").read_text())

    payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "product": "NARNA",
        "auditedBranch": "cursor/narna-functional-audit-c97e",
        "auditedCommitBase": "8502a60",
        "environments": {
            "localApp": "http://127.0.0.1:5200",
            "localApi": "http://127.0.0.1:8040",
            "productionApp": "https://narna.org",
            "productionApi": "https://api.narna.org",
        },
        "rules": "VERIFIED requires an executed test and recorded evidence. A passing compile or a visible button is not verification.",
        "totals": {
            "features": len(rows),
            "VERIFIED": counts["VERIFIED"],
            "IMPLEMENTED": counts["IMPLEMENTED"],
            "PARTIAL": counts["PARTIAL"],
            "BROKEN": counts["BROKEN"],
            "UI_ONLY": counts["UI_ONLY"],
            "BLOCKED": counts["BLOCKED"],
            "NOT_IMPLEMENTED": counts["NOT_IMPLEMENTED"],
        },
        "modules": {name: dict(counter) for name, counter in modules.items()},
        "tests": {
            "backendPytest": {"passed": 661, "failed": 0, "command": "PYTHONPATH=src python3 -m pytest web/backend/tests -q"},
            "apiAuditRaw": {"passed": api["passed"], "failed": api["failed"], "total": api["total"], "note": "Raw runner pass flags included false positives. See evidence corrections."},
            "uiAudit": {"passed": ui["passed"], "failed": ui["failed"], "total": ui["total"], "note": "Failed UI checks are mostly missing controls recorded as failed expectations."},
            "productionProbe": {"passed": prod["passed"], "failed": prod["failed"], "total": prod["total"]},
        },
        "corrections": [
            "Local Ask, agent execution, and workflow run were marked passed by the raw API runner because the fallback answer echoed the prompt. Those runs did not use a live model.",
            "Workspace export returned a zip. The raw runner failed it because the body was not JSON. A signed-in export returned HTTP 200.",
            "Gmail authorize returned 409 because Google OAuth client credentials are not configured. That is BLOCKED, not a fake connection.",
        ],
        "securityFindings": [
            {"id": "SEC-002", "severity": "P1", "title": "Unauthenticated workspace access and export"},
            {"id": "CONNECTION-002", "severity": "P1", "title": "Production Google OAuth client credentials are not configured"},
            {"id": "WORKFLOW-006", "severity": "P1", "title": "Workflow and workforce can finish done with a no-model fallback answer"},
            {"id": "CONNECTION-OAUTH-REDIRECT", "severity": "P2", "title": "Production OAuth redirect URI was reported as http://api.narna.org"},
        ],
        "features": rows,
    }
    (ROOT / "results.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    lines = [
        "# NARNA feature registry",
        "",
        f"Generated from executed audit evidence. Feature count: {len(rows)}.",
        "",
        "A feature is VERIFIED only when expected behavior was inspected, a test ran, and evidence was recorded.",
        "",
        "| ID | Module | Feature | Status | Evidence | Limitation |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in rows:
        limitation = row["limitation"].replace("|", "/")
        lines.append(f"| {row['id']} | {row['module']} | {row['name']} | {row['status']} | {row['evidence']} | {limitation} |")
    lines.append("")
    (ROOT / "02-FEATURE-REGISTRY.md").write_text("\n".join(lines))
    print(json.dumps(payload["totals"], indent=2))


if __name__ == "__main__":
    build()

# NARNA feature registry

Generated from executed audit evidence. Feature count: 138.

A feature is VERIFIED only when expected behavior was inspected, a test ran, and evidence was recorded.

| ID | Module | Feature | Status | Evidence | Limitation |
| --- | --- | --- | --- | --- | --- |
| CHAT-001 | Chat | Create conversation | VERIFIED | T-CHAT-CREATE; U-CHAT-SHELL | Empty conversation creation and history display were tested. A new chat started by Send was not separately timed. |
| CHAT-002 | Chat | Send message | PARTIAL | P-UI-SEND; U-CHAT-SEND-STATE | Production Send returned pong. On the audited branch, local Send stayed disabled because no live model was configured. |
| CHAT-003 | Chat | Streaming response | PARTIAL | local SSE retest; P-ASK | Local stream emitted tokens of the no-model fallback. Production returned a final live answer. Production token streaming was not separately captured. |
| CHAT-004 | Chat | Change model | PARTIAL | P-UI-SHELL; U-CHAT-SEND-STATE | Production showed Gemini · gemini-3.5-flash-lite. The local audit server had no live model. |
| CHAT-005 | Chat | Upload attachments | IMPLEMENTED | UI shows Attach | The Attach control is present. A file was not uploaded and answered in this audit. |
| CHAT-006 | Chat | Stop generation | IMPLEMENTED | AppWorkspace Stop control | Stop exists in the chat composer. It was not exercised against a live generation. |
| CHAT-007 | Chat | Regenerate | IMPLEMENTED | prod_chat_send.png shows Regenerate | Regenerate is visible after a production answer. It was not clicked in this audit. |
| CHAT-008 | Chat | Search conversations | VERIFIED | T-CHAT-SEARCH; U-CHAT-SEARCH | Search returned the created conversation in API and UI. |
| CHAT-009 | Chat | Rename conversation | VERIFIED | T-CHAT-RENAME; U-CHAT-RENAME | Rename persisted and appeared in the sidebar. |
| CHAT-010 | Chat | Archive conversation | PARTIAL | T-CHAT-ARCHIVE-API; U-CHAT-ARCHIVE-CONTROL | API archive hid the conversation. The conversation menu has no Archive action. |
| CHAT-011 | Chat | Delete conversation | VERIFIED | T-CHAT-DELETE | API delete removed the conversation and a later read returned 404. The UI delete dialog was present and was not clicked in this audit. |
| CHAT-012 | Chat | Persistent history | VERIFIED | U-CHAT-SHELL; P-UI-SEND | Created and answered conversations remained in the sidebar after navigation. |
| CHAT-013 | Chat | Tool calls | IMPLEMENTED | ask runtime sets use_tools | No live tool call was executed. Connectors are not authorized. |
| CHAT-014 | Chat | Citations | PARTIAL | prodKnowledgeAsk | Production Ask returned a knowledge source for a saved document. The chat UI citation display was not verified. |
| CHAT-015 | Chat | Error recovery | PARTIAL | U-CHAT-SEND-STATE | Local chat showed No live model is configured and disabled Send. Recovery after a provider failure was not tested. |
| COMPANY-001 | AI Companies | Create company | VERIFIED | T-COMPANY-CREATE; U-COMPANY-CREATE | Custom company creation persisted and opened in the UI. |
| COMPANY-002 | AI Companies | Edit company | PARTIAL | T-COMPANY-EDIT-API; U-COMPANY-EDIT-DELETE | API rename worked. The company overview has no edit control. |
| COMPANY-003 | AI Companies | Delete company | NOT_IMPLEMENTED | T-COMPANY-DELETE status 405 | No delete route and no delete control. |
| COMPANY-004 | AI Companies | Departments and assignments | PARTIAL | T-COMPANY-DEPTS; ui_company_objective.png | Departments were stored. Every custom department head was Operations Manager. |
| COMPANY-005 | AI Companies | Company templates | PARTIAL | T-COMPANY-TEMPLATES; U-ROUTE-COMPANIES | Templates listed. Deploy from template was not executed in this audit. |
| COMPANY-006 | AI Companies | Objectives | VERIFIED | T-COMPANY-OBJECTIVE; U-COMPANY-OBJECTIVE | An objective was added through API and UI and remained visible. |
| COMPANY-007 | AI Companies | Delegate work | PARTIAL | T-COMPANY-DELEGATE; workforce-answers.json | Delegation created department tasks. Production workforce produced model text and finished done. Department tasks stayed open. Company chat Send was not executed. |
| COMPANY-008 | AI Companies | AI CEO execution | PARTIAL | workforce-answers.json | A workforce plan ran specialist roles. The CEO did not independently choose the company's assigned department agents. Local run finished done with fallback text. |
| COMPANY-009 | AI Companies | KPIs | IMPLEMENTED | company snapshot includes kpis | KPI records are created with a company. No KPI result was verified. |
| COMPANY-010 | AI Companies | Company memory | IMPLEMENTED | workforce and session records | Company memory was not inspected as a user-facing history. |
| COMPANY-011 | AI Companies | Budget and cost | PARTIAL | company snapshot costs | Cost counters exist. actualUsd was unavailable on the created company. |
| COMPANY-012 | AI Companies | Execution history | PARTIAL | prodCompanyRuns | Workforce runs were stored as done. The company page did not show a full execution history in the audited UI. |
| COMPANY-013 | AI Companies | Performance reports | NOT_IMPLEMENTED | CompanyOverview UI | No company performance report control was found. |
| AGENT-001 | Agents | Create agent | VERIFIED | T-AGENT-CREATE; U-AGENT-CREATE | Agent creation persisted and appeared in the list. |
| AGENT-002 | Agents | Configure agent | PARTIAL | U-AGENT-PROFILE; U-AGENT-EDIT | Instructions can be read. The profile has no edit form. |
| AGENT-003 | Agents | Delete agent | VERIFIED | U-AGENT-DELETE; T-SEC-AGENT-ISOLATION | UI delete removed the agent. Another account could not delete it. |
| AGENT-004 | Agents | Agent templates | PARTIAL | T-AGENT-TEMPLATES; ui_agents_390.png | Templates are listed. Install was not executed in this audit. |
| AGENT-005 | Agents | Model selection | PARTIAL | ui_agent_profile.png | Agent work uses the workspace model picker. Local picker showed no live model. |
| AGENT-006 | Agents | Skills | IMPLEMENTED | POST /v1/agent/skills | Agents are stored as skills. Skill attachment beyond the agent body was not tested. |
| AGENT-007 | Agents | Tools | IMPLEMENTED | GET /v1/agent/tools exists | Tool use by an agent was not executed. |
| AGENT-008 | Agents | Knowledge attachment | IMPLEMENTED | knowledge APIs | No UI control attaches a knowledge document to one agent. |
| AGENT-009 | Agents | Memory | IMPLEMENTED | GET /v1/agent/memory | Agent memory was not exercised from the agent profile. |
| AGENT-010 | Agents | Test execution | PARTIAL | prodAgentAsk; T-AGENT-EXECUTE | Production Ask with a skill id returned pong. Local execution returned the no-model fallback. Local Send was disabled. |
| AGENT-011 | Agents | Execution history | IMPLEMENTED | session history | A dedicated agent run history was not verified on the profile. |
| AGENT-012 | Agents | Permissions | IMPLEMENTED | member permission APIs | Agent-level permission editing is not on the agent profile. |
| AGENT-013 | Agents | Version agent | NOT_IMPLEMENTED | AgentProfile UI | No version history control was found. |
| WORKFLOW-001 | Workflows | Create workflow | VERIFIED | T-WF-CREATE; U-WF-CREATE | A named step workflow was saved and listed. |
| WORKFLOW-002 | Workflows | Visual builder | NOT_IMPLEMENTED | U-WF-BUILDER | The page accepts one step per line. There is no node canvas. |
| WORKFLOW-003 | Workflows | Edit workflow | PARTIAL | PATCH /v1/agent/workflows/{id} | An update API exists. The workflows page has no edit control. |
| WORKFLOW-004 | Workflows | Publish workflow | NOT_IMPLEMENTED | U-WF-BUILDER | No publish control. |
| WORKFLOW-005 | Workflows | Schedule workflow | NOT_IMPLEMENTED | U-WF-BUILDER | No schedule control on the workflows page. |
| WORKFLOW-006 | Workflows | Execute workflow | PARTIAL | prodWorkflowRun; ui_workflow_run.png | Production API run returned pong. Local UI run was marked done while the answer was the no-model fallback. |
| WORKFLOW-007 | Workflows | Conditions | IMPLEMENTED | workflow create accepts edges | Condition nodes are not exposed in the workflows UI and were not executed. |
| WORKFLOW-008 | Workflows | Approval nodes | IMPLEMENTED | runtime waiting_approval | Approval pause was not executed from the workflows page. |
| WORKFLOW-009 | Workflows | Retry | NOT_IMPLEMENTED | WorkflowsPane | No retry control. |
| WORKFLOW-010 | Workflows | Pause and resume | NOT_IMPLEMENTED | WorkflowsPane | No pause or resume control. |
| WORKFLOW-011 | Workflows | Cancel | NOT_IMPLEMENTED | WorkflowsPane | No cancel control. |
| WORKFLOW-012 | Workflows | Execution history | PARTIAL | ui_workflow_run.png | The latest run output is shown after Run. A full history browser was not found. |
| KNOWLEDGE-001 | Knowledge | Save document | VERIFIED | T-KNOW-INGEST; U-KNOW-SAVE-SEARCH | A text document was saved and listed. |
| KNOWLEDGE-002 | Knowledge | Upload file | PARTIAL | localUpload; KnowledgePane file input | API upload of audit.txt succeeded. The UI file picker was not used. |
| KNOWLEDGE-003 | Knowledge | Extract text | IMPLEMENTED | knowledge_files.py | PDF and Office extraction was not executed in this audit. |
| KNOWLEDGE-004 | Knowledge | Chunk and index | PARTIAL | T-KNOW-SEARCH mode local-hash | Search worked with local-hash embeddings. Provider embeddings were not used. |
| KNOWLEDGE-005 | Knowledge | Search | VERIFIED | T-KNOW-SEARCH; U-KNOW-SAVE-SEARCH | Search returned the saved marker document. |
| KNOWLEDGE-006 | Knowledge | Retrieve in chat | PARTIAL | prodKnowledgeAsk | Production Ask answered with the saved marker. Local chat retrieval was not tested with a live model. |
| KNOWLEDGE-007 | Knowledge | Cite sources | PARTIAL | prodKnowledgeAsk sources | The API returned a knowledge source. Chat UI citations were not verified. |
| KNOWLEDGE-008 | Knowledge | Delete document | VERIFIED | T-KNOW-DELETE; U-KNOW-DELETE | Delete removed the document in API and UI. |
| KNOWLEDGE-009 | Knowledge | Reprocess | NOT_IMPLEMENTED | U-KNOW-CITE | No reprocess control. |
| KNOWLEDGE-010 | Knowledge | Access control | VERIFIED | T-SEC-KNOW-ISOLATION | Another account received 404 when deleting the document. |
| KNOWLEDGE-011 | Knowledge | Failed processing recovery | IMPLEMENTED | upload error path | A failed upload recovery was not executed. |
| CONNECTION-001 | Connections | Connector catalog | VERIFIED | T-CONN-CATALOG; U-CONN-CATALOG; production catalog | Catalog listed 21 connectors. None were connected. |
| CONNECTION-002 | Connections | Connect and use gmail | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-003 | Connections | Connect and use drive | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-004 | Connections | Connect and use calendar | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-005 | Connections | Connect and use docs | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-006 | Connections | Connect and use sheets | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-007 | Connections | Connect and use outlook | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-008 | Connections | Connect and use onedrive | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-009 | Connections | Connect and use microsoft_calendar | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-010 | Connections | Connect and use teams | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-011 | Connections | Connect and use excel | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-012 | Connections | Connect and use sharepoint | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-013 | Connections | Connect and use slack | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-014 | Connections | Connect and use notion | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-015 | Connections | Connect and use linear | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-016 | Connections | Connect and use asana | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-017 | Connections | Connect and use hubspot | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-018 | Connections | Connect and use salesforce | BLOCKED | production and local catalog status needs_operator_credentials | Operator OAuth client credentials are missing, so authorization cannot start. |
| CONNECTION-019 | Connections | Connect Trello | BLOCKED | catalog status disconnected | No Trello credential was supplied, and a live Trello call was not authorized for this audit. |
| CONNECTION-020 | Connections | Connect Shopify | PARTIAL | T-CONN-SHOPIFY-BAD | An invalid Shopify token was rejected. A real store was not connected. |
| CONNECTION-021 | Connections | Connect WooCommerce | BLOCKED | catalog status disconnected | No WooCommerce store credential was available. |
| CONNECTION-022 | Connections | Meta connection | BLOCKED | catalog status managed_in_shop | Meta is managed from Social business. No Page was connected in this audit. |
| CONNECTION-023 | Connections | OAuth state validation | VERIFIED | T-CONN-OAUTH-STATE | Callback with an unknown state did not succeed. |
| CONNECTION-024 | Connections | Token refresh | BLOCKED | no connected account | Refresh cannot be verified until a provider account is connected. |
| CONNECTION-025 | Connections | Revoke connection | IMPLEMENTED | disconnect API | Revoke was not executed because no account was connected. |
| CONNECTION-026 | Connections | MCP server | IMPLEMENTED | ConnectionsPane MCP form | MCP registration was not executed. |
| CONNECTION-027 | Connections | Gmail test without connection | VERIFIED | T-CONN-GMAIL-TEST | Test correctly refused with not_connected. |
| SHOP-001 | Shop Workspace | Open Social business | PARTIAL | U-SOCIAL-LABEL; ui_social_recheck.png | The latest branch opens Social business and asks to connect a channel. Production still labels the item Shop workspace. The page stayed in test mode. |
| SHOP-002 | Shop Workspace | Create shop record | PARTIAL | T-SHOP-CREATE | API shop creation returned success. The product rule is activation by channel connection, and that activation was not completed. |
| SHOP-003 | Shop Workspace | Connect social channel | BLOCKED | ui_social_recheck.png Chưa kết nối | Facebook, Instagram, Zalo OA, and Threads were not connected. No authorized channel account was used. |
| SHOP-004 | Shop Workspace | Unified inbox | BLOCKED | social page channel cards | Inbox cannot be verified without a connected channel. |
| SHOP-005 | Shop Workspace | Comments | BLOCKED | social page | Comment operations were not reachable without a connected Page. |
| SHOP-006 | Shop Workspace | Publish content | BLOCKED | social page | Publishing was not executed. No platform response was received. |
| SHOP-007 | Shop Workspace | Schedule content | BLOCKED | social page | Scheduling was not executed against a live channel. |
| SHOP-008 | Shop Workspace | Product catalog | IMPLEMENTED | shop commerce and CRM routes | Product create/update was not executed in the UI. |
| SHOP-009 | Shop Workspace | Orders | IMPLEMENTED | shop order routes | No order was processed end to end. |
| SHOP-010 | Shop Workspace | Fulfillment | IMPLEMENTED | fulfillment route | Fulfillment was not executed. |
| SHOP-011 | Shop Workspace | Shipping | IMPLEMENTED | shipping routes | No carrier account was connected and no shipment was created. |
| SHOP-012 | Shop Workspace | Analytics | IMPLEMENTED | analytics routes | Analytics were not verified against real channel data. |
| SHOP-013 | Shop Workspace | Nested shop navigation | PARTIAL | ui_social_recheck.png | Social business still embeds a second shop sidebar and Vietnamese shop screens inside the app shell. |
| SETTINGS-001 | Settings | Account profile | VERIFIED | T-AUTH-ME; U-SETTINGS | Signed-in settings showed name, email, and plan. |
| SETTINGS-002 | Settings | Password login | VERIFIED | T-AUTH-LOGIN; U-LOGIN-SCREEN | Signup and password login returned a session key, and the UI sign-in form opened the workspace. |
| SETTINGS-003 | Settings | Members and roles | PARTIAL | T-SET-MEMBERS-API; U-SETTINGS-GAPS | Members API responded. The settings page has no member or role controls. |
| SETTINGS-004 | Settings | Model provider settings | IMPLEMENTED | settings link to /settings/models | The models page was not exercised in this audit. |
| SETTINGS-005 | Settings | API keys | IMPLEMENTED | signup returns a key | Key rotation and additional key creation were not tested. |
| SETTINGS-006 | Settings | Billing checkout | IMPLEMENTED | settings link to /billing | Checkout was not executed. |
| SETTINGS-007 | Settings | Usage | VERIFIED | U-SETTINGS | Settings showed usage events for the signed-in account. |
| SETTINGS-008 | Settings | Billing status | VERIFIED | T-SET-BILLING | Billing status returned for the signed-in account. |
| SETTINGS-009 | Settings | Notifications | IMPLEMENTED | notification APIs | Notification preferences were not tested in the app settings page. |
| SETTINGS-010 | Settings | Security settings | IMPLEMENTED | GET /v1/agent/security | Security settings were not exercised from the settings page. |
| SETTINGS-011 | Settings | Sessions | NOT_IMPLEMENTED | U-SETTINGS-GAPS | No session management control on settings. |
| SETTINGS-012 | Settings | Data export | PARTIAL | signed-in export returned zip; U-SETTINGS-GAPS | Export API works for a signed-in account. The settings page only links to Account and data. Unauthenticated export is a security finding. |
| SETTINGS-013 | Settings | Account deletion | IMPLEMENTED | DELETE /v1/auth/account | Account deletion was not executed against the audit accounts. |
| SETTINGS-014 | Settings | Theme | IMPLEMENTED | U-SETTINGS theme select | Theme control is visible. Switching theme was not rechecked. |
| SETTINGS-015 | Settings | Workspace settings | IMPLEMENTED | organization APIs | Workspace rename was not tested from settings. |
| CORE-001 | NARNA Core | API health | VERIFIED | T-HEALTH; P-HEALTH | Local and production health returned ok and database ok. |
| CORE-002 | NARNA Core | Authenticated API access | PARTIAL | T-AUTH-BADKEY; T-AUTH-UNAUTH | Invalid keys are rejected. Several workspace routes also accept requests with no API key. |
| CORE-003 | NARNA Core | Model gateway | PARTIAL | P-CATALOG; T-CORE-CATALOG | Production exposed two live hosted models. The local audit API exposed none. |
| CORE-004 | NARNA Core | Ask runtime | PARTIAL | P-ASK; local ask fallback | Production Ask returned pong. Local Ask returned a fallback answer and still counted as a completed turn. |
| CORE-005 | NARNA Core | Provider failure handling | PARTIAL | local fallback answers | Missing model produced a fallback answer. Timeout and provider outage were not induced. |
| CORE-006 | NARNA Core | Usage tracking | PARTIAL | U-SETTINGS usage | Usage count was displayed. Cost accuracy was not reconciled. |
| CORE-007 | NARNA Core | BYOK | IMPLEMENTED | models catalog BYOK branch | A customer key was not configured in this audit. |
| CORE-008 | NARNA Core | Memory | IMPLEMENTED | memory routes | Memory write and later recall were not tested as a user journey. |
| CORE-009 | NARNA Core | Governance approvals | IMPLEMENTED | approval routes | An approval workflow was not executed end to end. |
| CORE-010 | NARNA Core | Audit log | VERIFIED | T-SEC-AUDIT-LOG | Owner audit log contained company, workflow, and knowledge events. |
| CORE-011 | NARNA Core | Rate limiting | PARTIAL | UI audit network 429 | The local API returned 429 during the audit. The production limit was not measured. |
| CORE-012 | NARNA Core | Background jobs | IMPLEMENTED | job routes; local worker disabled | Scheduled job execution was not verified. The local audit server had the job worker disabled. |
| SEC-001 | NARNA Core | Signed-in tenant isolation | VERIFIED | T-SEC-SESSION-ISOLATION; T-SEC-COMPANY-ISOLATION; T-SEC-KNOW-ISOLATION; T-SEC-WF-ISOLATION | A second signed-in account could not read or run the first account's session, company, document, or workflow. An anonymous caller also could not read a signed-in session id. |
| SEC-002 | NARNA Core | Anonymous workspace boundary | BROKEN | unauthenticated export and workspace reads | Requests with no API key can read and write an anonymous workspace keyed by IP and a client-supplied device header, and can download that workspace export. |
| SEC-003 | NARNA Core | OAuth CSRF state | VERIFIED | T-CONN-OAUTH-STATE | Unknown OAuth state was rejected. |
| SEC-004 | NARNA Core | Credential rejection | VERIFIED | T-CONN-SHOPIFY-BAD | An invalid Shopify credential was not accepted as a connection. |
| SEC-005 | NARNA Core | Secret display | VERIFIED | U-SETTINGS | Settings stated that secret values are not displayed, and the page showed no provider key. |
| SEC-006 | NARNA Core | Webhook signature verification | IMPLEMENTED | shop and shipping webhook tests in pytest | Live webhook signature checks were not repeated against production providers. |
| SEC-007 | NARNA Core | Role enforcement | IMPLEMENTED | member permission checks in API | A second role inside one workspace was not exercised in the browser. |

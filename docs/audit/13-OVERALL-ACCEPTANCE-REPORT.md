# Overall acceptance report

NARNA is not accepted as a complete production system.

The registry contains 138 features. Counts:

| Status | Count |
| --- | --- |
| VERIFIED | 27 |
| IMPLEMENTED | 37 |
| PARTIAL | 36 |
| BROKEN | 1 |
| UI_ONLY | 0 |
| BLOCKED | 26 |
| NOT_IMPLEMENTED | 11 |

No module is fully verified.

## Test counts

- Backend pytest: 661 passed, 0 failed
- Raw local API runner: 50 passed, 4 failed, 54 total. Several raw passes were false positives. See `evidence/corrections.json`.
- Local UI audit: 27 passed checks, 6 failed checks, 33 total. The failed checks are missing Archive, agent edit, company edit/delete, workflow lifecycle controls, knowledge citations/reprocess, and settings gaps.
- Production probe: 13 passed, 2 failed, 15 total. Failures: unauthenticated session list returned 200, and production still shows Shop workspace.
- Follow-up production checks: agent Ask returned `pong`, workflow run returned `pong`, knowledge Ask returned `amber compass` with a source, company workforce finished with model text.

## Ready for limited use

These behaviors were executed and evidenced. They are not a claim that the surrounding module is production-complete.

- Production chat can send and receive a live Gemini answer, and history remains visible.
- Signup and password login open a workspace.
- Conversation search, rename, and API delete work.
- Agents can be created and deleted.
- Companies can be created, renamed by API, and given an objective.
- Workflows can be created. A production workflow run returned a live answer.
- Knowledge text can be saved, searched, and deleted. Production chat retrieved a saved marker.
- Signed-in accounts could not read each other's checked records.
- Settings can show account, plan, and usage.

## Not ready for production

- Any Gmail, Drive, or other OAuth connection
- Gmail or Drive use inside chat or agents
- Social publishing, inbox, comments, orders, and shipping
- Company deletion, correct department staffing, and a closed delegation cycle
- Workflow schedule, pause, retry, cancel, and honest failure when no model answers
- Agent editing and versioning
- Unauthenticated workspace export
- Local branch chat, which had no live model in this audit
- Production Social business rename, which is not deployed

## Critical security findings

1. Unauthenticated workspace reads and workspace export.
2. Production OAuth connectors blocked by missing operator credentials.
3. AI runs can be marked done after a fallback answer.

## Top missing or broken functions

1. Gmail connect and read
2. Google Drive connect and read
3. Other OAuth provider connects
4. Social channel connect and publish
5. Unified inbox reply
6. Order processing
7. Shipping
8. Company delete
9. Company edit UI
10. Correct department agent assignment
11. CEO delegation that completes department tasks
12. Company performance report
13. Conversation archive UI
14. Agent edit
15. Workflow builder and schedule
16. Workflow pause, retry, and cancel
17. Knowledge reprocess
18. Chat citation display
19. Settings members, sessions, and deletion
20. Authenticated-only workspace export

## Acceptance rule

Compilation, a visible button, and a `done` status are not acceptance. A feature stays unverified until the user journey works and the evidence is recorded.

Quality Center reads `docs/audit/results.json`. It does not invent these counts.

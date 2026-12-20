# Workflow and knowledge test report

## Workflows

Create and list were verified in API and UI.

Run is partial:

- Production API run of a one-step workflow returned status `done` and answer `pong`.
- Local UI run displayed `done` and the no-model fallback. Screenshot: `ui_workflow_run.png`.

Not implemented on the workflows page: visual builder, publish, schedule, retry, pause, resume, and cancel. Edit exists as an API and was not exposed in the UI.

A workflow marked `done` after a fallback answer is not a successful business execution.

## Knowledge

| ID | Check | Status | Evidence |
| --- | --- | --- | --- |
| KNOWLEDGE-001 | Save | VERIFIED | API and UI |
| KNOWLEDGE-002 | Upload | PARTIAL | API upload of `audit.txt` succeeded. UI picker unused. |
| KNOWLEDGE-004 | Index | PARTIAL | Search mode `local-hash` |
| KNOWLEDGE-005 | Search | VERIFIED | API and UI |
| KNOWLEDGE-006 | Chat retrieval | PARTIAL | Production Ask answered `amber compass` from the saved document |
| KNOWLEDGE-007 | Citations | PARTIAL | API source `Prod handbook`. UI citation not verified. |
| KNOWLEDGE-008 | Delete | VERIFIED | API and UI |
| KNOWLEDGE-009 | Reprocess | NOT_IMPLEMENTED | No control |
| KNOWLEDGE-010 | Access control | VERIFIED | Other account could not delete the document |

PDF, DOCX, and failed-processing recovery were not executed.

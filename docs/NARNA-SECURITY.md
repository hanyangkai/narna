# NARNA security notes

**Updated:** 2026-12-20

## Fixed in this slice

- Session ids are validated before they become filenames. Path-like ids are rejected.
- Conversation list, read, rename, and delete use the same tenant resolution as Ask. One device or org cannot read another tenant's session by id.
- Projects and newly created skills use that same tenant workspace.
- `POST /v1/policy/evaluate` and `POST /v1/decision/evaluate` now use the request tenant workspace instead of `Path.cwd()`.

## Still true

- Cloud Ask without a caller key uses the hosted free model when the server has a Gemini or shop OpenRouter key. Otherwise it stays in mock mode. Keys sent from the browser stay in the request and in browser storage.
- Shell tools can return `needsApproval`. Ask still asks the user to approve by sending a follow-up. That is not a full approval center.
- ADQA scores answers after generation. It is not yet a pre-action gate for every tool.
- Retrieved web pages, files, and tool output remain untrusted. This slice does not add a new prompt-injection filter.

## Remaining tenant debt

Many cloud routes still construct engines with `Path.cwd()`, including several Decision OS, connect, knowledge, durable memory, and Guardian endpoints. Those routes need the same tenant workspace treatment. Until then, do not treat them as isolated multi-tenant storage.

## Secrets

This change does not log or return API keys. Template and session APIs return conversation text and skill bodies only.

## Deletion

Deleting a conversation removes that session file for the current tenant. It does not delete Decision Memory, traces, or skills created during the conversation.

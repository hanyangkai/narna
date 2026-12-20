# NARNA security notes

**Updated:** 2026-12-20

## Fixed in this slice

- Session ids are validated before they become filenames. Path-like ids are rejected.
- Conversation list, read, rename, and delete use the same tenant resolution as Ask. One device or org cannot read another tenant's session by id.
- Projects and newly created skills use that same tenant workspace.
- `POST /v1/policy/evaluate` and `POST /v1/decision/evaluate` now use the request tenant workspace instead of `Path.cwd()`.

## Still true

- Cloud Ask without a caller key uses the hosted free model when the server has a Gemini or shop OpenRouter key. Otherwise it stays in mock mode. Keys sent from the browser stay in the request and in browser storage.
- Ask tools at action level 3 or 4 are held before execution. The approval inbox can approve or deny them. Approval then runs the stored tool call.
- ADQA still scores the finished answer. Consequential tools also get a pre-action ADQA result, stored on the approval.
- Retrieved web pages, files, and tool output remain untrusted. This slice does not add a new prompt-injection filter.
- Remaining cloud workspace routes that used `Path.cwd()` or a shared `local` / `anon` tenant now resolve the request tenant workspace.
- Approvals and consequential tool decisions append to a hash-chained audit log. `GET /v1/agent/audit` returns the verification result.
- Organization roles are owner, admin, member, and viewer. The first caller on an empty workspace becomes owner. A viewer can read and cannot create tasks. Invites are single-use and bind the joining device to that organization.
- Ask, task writes, and knowledge ingest append audit events. Cost records store estimates separately from actual provider cost.

## Secrets

This change does not log or return API keys. Template and session APIs return conversation text and skill bodies only.

## Deletion

Deleting a conversation removes that session file for the current tenant. It does not delete Decision Memory, traces, or skills created during the conversation.

An organization manager can delete conversations, knowledge documents, artifacts, and scoped memory for that workspace. The audit chain and member list stay. OAuth tokens are stored in the tenant workspace and are removed when the connector is disconnected.

Connector sync sends the stored token to the provider and saves only a short summary. The sync response does not return the token.

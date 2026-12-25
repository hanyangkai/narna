# NARNA `/app` UX specification

**Date:** 2026-12-20  
**Status:** Current `/app` behavior after the Connections center. This is not a claim that `/app` matches Claude or Grok.

## Shell

`/app` is a signed-in workspace without the marketing header.

Left sidebar:

- New chat
- Conversation search
- Recent conversations, with rename and delete
- AI Companies, Agents, Workflows, Knowledge, Connections, Settings
- Shop workspace link

Main area:

- Empty chat or conversation
- Composer with Chat, Agent, and AI Company modes
- Model selector fed by `GET /v1/agent/models/catalog`
- Text attachments
- Collapsible context panel

## Modes

| Mode | Send path |
| --- | --- |
| AI Chat | `POST /v1/agent/ask/stream` |
| Agent | Same Ask stream with `skillId` |
| AI Company | Create objective, delegate, poll workforce |

All three use the org workspace. Connector tools are registered on the shared Ask toolbelt, so Agent and AI Company can call them when a live model runs tools.

## Connections

`/app/connections` is the account manager described in `docs/NARNA-CONNECTIONS-UX.md`.

## Still outside this shell

- Model keys are edited at `/settings/models`.
- Shop channel connection stays at `/shop`.
- Workflows and Knowledge remain list pages, not full editors.
- Company stop does not cancel the workforce run.
- Markdown rendering covers headings, lists, tables, and code. Italic, numbered lists, and images are incomplete.

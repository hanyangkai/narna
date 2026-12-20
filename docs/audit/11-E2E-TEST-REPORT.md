# End-to-end business scenarios

## Scenario 1 — New user, workspace, chat, saved conversation

Production: signup API created an account. The browser opened the workspace with that account. Chat Send returned `pong`, and the conversation remained in history. Status: partial success for chat. Workspace creation was implicit in signup. The local branch could not send because no live model was configured.

## Scenario 2 — Agent, knowledge, permissions, execute, inspect

Production: an agent skill was created and Ask with that skill id returned `pong`. A knowledge document was saved, searched, and later used by Ask, which answered `amber compass` and returned a source. Permission grants for tools were not configured. Local agent Send was disabled. Status: partial.

## Scenario 3 — AI Company, objectives, departments, agents, delegation, report

Company create, departments, and objective worked. Delegation created tasks and a workforce run. Production workforce returned model text and status `done`. Department tasks stayed `open`. No finished company report appeared on the company page. Local workforce finished `done` with fallback answers. Status: partial. Not accepted as a completed company workflow.

## Scenario 4 — Workflow, trigger, agent, execute, logs

A workflow was created and run. Production API run returned `pong`. Local UI run showed `done` with a fallback answer. Trigger, schedule, and a full log browser were not available on the workflows page. Status: partial.

## Scenario 5 — Google account, Gmail or Drive tools, revoke

Blocked. Production and local catalogs report missing Google OAuth client credentials. Authorize returned 409. No email was read. Revoke was not reached.

## Scenario 6 — Social account, publish, platform response, activity

Blocked. Social business required a channel connection. Cards showed not connected. No post was published and no platform response was received.

## Scenario 7 — Shop, channel, product, order, shipping

Blocked for the live business path. No sales channel or carrier was connected. Product, order, and shipping screens were not completed end to end.

## Blockers

- Google, Microsoft, Slack, Notion, Linear, Asana, HubSpot, and Salesforce operator OAuth credentials are missing on the tested production catalog.
- No authorized social Page or shop credential was available.
- The local audit API had no live model key.
- Production still serves the older Shop workspace label.

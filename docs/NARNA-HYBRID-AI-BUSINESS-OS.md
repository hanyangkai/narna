# NARNA — Hybrid AI Business OS

**Status:** Strategic direction approved  
**Product:** NARNA  
**Positioning:** The operating system for AI-native businesses  
**Tagline:** Build AI Companies. Connect Your Business. Let AI Operate.

## Product definition

NARNA is a Hybrid AI Business OS. A customer can start with one agent, expand into an AI Company, and connect that company to real business operations without changing platforms.

NARNA sells an AI Company as the main product. Social business is the operating layer that lets the company act on connected channels. It is not a separate shop login and it is not a second product.

## What stays

- One signed-in workspace and one credential.
- Guest chat with the existing free-turn limit.
- Social business activates only after a channel is connected. No shop name is required.
- Universal Connect, the credential vault, and write approvals.
- Plan purchase inside Settings.
- Existing Ask runtime, skills, workflows, knowledge, and shop APIs.

## AI Company

Each signed-in workspace has a default AI Growth Company. The company has an AI CEO, departments, agents, objectives, and tasks.

Creating the company installs base skills for operations, research, content, sales and care, catalog and orders, and metrics. The six Social business skills are wrapped as company skills and still follow the shop on/off switches. Each Universal Connect app has a how-to skill. Those skills never include tokens.

Long results from finished work are saved as company documents. Company, skill, and document metadata is stored in Postgres, and the older tenant files are still read. A company run keeps going if the page is closed, and an interrupted run is resumed by the job ticker.

A task record is not execution. Delegation runs the department agent through the shared Ask runtime and stores the real result. If no live model answers, the task is `blocked`, not `done`.

## Business operations

Social inbox, content, catalog, orders, customers, and analytics belong to the company. Ask can read that company's Social business knowledge and cites it as a source.

Facebook Page is the first commercial channel. A connector is not live until authorization and a real provider operation succeed. Shopee buyer chat stays hidden where the API does not support it.

## Execution integrity

Completed work requires a real model result and, for external actions, a verified provider outcome. Trial replies, missing credentials, and failed tools are `failed` or `blocked`.

## Delivery order

1. Security and execution integrity.
2. AI Company core: default company, CEO delegation, department execution, task lifecycle.
3. Social business MVP on a verified Facebook Page workflow.
4. Analytics, usage, billing, and acceptance.
5. Additional connectors only after credentials, approval, and a live test.

The API and Postgres stay on one server. A company run, a scheduled agent job, or a shell command runs in its own container with only that tenant workspace, plus memory and CPU limits. Chat still uses the shared API process. When no account key is set, those jobs use the hosted Gemini model. This is not deployed until the change is merged and the server rebuild finishes.

The independent audit in PR #83 remains the baseline. This document does not mark any audited feature complete.

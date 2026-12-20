# AI core report

Mock or fallback answers are not treated as live model execution.

## Model gateway

Local audit account catalog: `liveAvailable=false`, zero models. The local API process had no Gemini or OpenRouter key.

Production audit account catalog: `liveAvailable=true`, two models. The production chat picker showed `Gemini · gemini-3.5-flash-lite`.

BYOK was not configured on the audit accounts.

## Ask runtime

Production `POST /v1/agent/ask` with `Reply with exactly the word pong.` returned `pong`.

Production Ask with a created skill id also returned `pong`.

Local Ask returned HTTP 200 and: `Chưa kết nối mô hình trực tiếp, nên đây là câu trả lời thử.` The local stream endpoint returned `text/event-stream` and token events for that same fallback.

A completed HTTP response with fallback text is not a successful model run.

## Agent runtime

Agent records can be created and read. Production execution of an agent prompt returned a live answer. Local agent execution returned the fallback. Tool calling, cancellation, timeout, and subagents were not executed as live runs.

## Company workforce

Production delegation started workforce run `wfrun_557db2dfecb1405fae488bc4ce2bc738`. The run status became `done`. Specialist answers were model text, not the fallback. Department tasks created by delegation were still `open` when the company was reread.

Local workforce also finished `done`. Every specialist answer was the no-model fallback.

The workforce plan used fixed roles: research, strategy, finance, marketing, verification, reporting. It did not show the company CEO assigning the work to the Marketing and Sales department agents.

## Workflows

Production workflow run returned status `done` and answer `pong`.

Local workflow run returned status `done` and the fallback answer. The UI showed the same result.

## Governance, memory, usage

Approval, memory, and model-policy APIs exist. They were not executed as complete user journeys. Settings showed a usage counter. Cost reconciliation was not performed.

## Conclusion

Production chat, agent Ask, workflow run, and knowledge retrieval produced live results in this audit. The local branch could not. A `done` status is not sufficient evidence of a real AI result.

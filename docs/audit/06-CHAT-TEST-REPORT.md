# Chat test report

## Results

| ID | Check | Status | Evidence |
| --- | --- | --- | --- |
| CHAT-001 | Create conversation | VERIFIED | API create and UI history |
| CHAT-002 | Send message | PARTIAL | Production UI returned pong. Local Send disabled. |
| CHAT-003 | Streaming | PARTIAL | Local SSE returned fallback tokens. Production final answer verified. |
| CHAT-004 | Model selection | PARTIAL | Production Gemini visible. Local no live model. |
| CHAT-005 | Attachments | IMPLEMENTED | Attach button present. Upload not executed. |
| CHAT-006 | Stop | IMPLEMENTED | Control exists. Not exercised. |
| CHAT-007 | Regenerate | IMPLEMENTED | Visible on production answer. Not clicked. |
| CHAT-008 | Search | VERIFIED | API and UI |
| CHAT-009 | Rename | VERIFIED | API and UI |
| CHAT-010 | Archive | PARTIAL | API works. UI missing. |
| CHAT-011 | Delete | VERIFIED | API delete and subsequent 404 |
| CHAT-012 | Persistent history | VERIFIED | Sidebar kept the conversation |
| CHAT-013 | Tool calls | IMPLEMENTED | Not executed |
| CHAT-014 | Citations | PARTIAL | Production API returned a knowledge source |
| CHAT-015 | Error recovery | PARTIAL | Local missing-model state observed |

## Production chat

A new production account signed in. After the model list loaded, Send was enabled. The message `Reply with exactly the word pong.` produced the answer `pong`, and the conversation stayed in history. Screenshot: `docs/audit/evidence/screenshots/prod_chat_send.png`.

## Local branch chat

The same workspace showed `No live model configured` and a disabled Send button. Screenshot: `docs/audit/evidence/screenshots/ui_chat_1440.png`.

Chat is not ready to call complete on the local branch without a configured model. Production chat answered one live prompt in this audit. Attachments, stop, regenerate, tool calls, and visible citations were not fully tested.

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

## Shared apps (`/a/<id>`)

A page made in the chat can be shared by link. The code is untrusted, so:

- It runs in a sandboxed frame without `allow-same-origin`. It cannot read the NARNA sign-in, cookies, or files on the device.
- Its policy blocks network requests, outside images, form posts, and moving its frame to another site. Scripts and fonts from a few public CDNs are allowed.
- `RTCPeerConnection` is only removed by script, because browsers do not all support a policy for it. Do not treat the frame as proof against a determined leak.
- The page around the app shows who made it, a warning about passwords, and a report button. A link out of the app needs a confirmation.
- An app that collects rows (`narna.data`) names its lists in a `narna-data` meta tag. Rows in a private list are shown only to their sender and the owner. The page then says that the owner sees what is sent. Rows that name a password or one-time code, or hold a card number, are refused.
- A row that a visitor takes back from a private list stays visible to the owner, marked as cancelled.
- The owner can send the rows of an app to a shop's orders and to a Google Sheet that NARNA makes for that app. Turning it on is the approval for the lines that follow. Cells are written as plain text, so a visitor cannot plant a formula. The app itself never sees the shop, the sheet, or the connection.
- An owner can invite accounts to see, comment on, or change an app (`shared_access.py`). An invite link works once, for 14 days, and only its hash is stored. Its token follows a `#`, so it is not in server logs. Turning an app off, its connections, and its people stay with the owner.
- An app for invited people opens with a cookie that covers only its own path. NARNA's page gets it after sign-in; the app's frame never sees the sign-in. The access is checked on every request, so taking it back works at once.
- When a person points at a part of an app, the app reports what was tapped. That text is a stranger's, so it is only shown as text and goes into a message that the person reads and sends.
- `narna.ask` works only after the owner turns it on for an app. The model gets the owner's facts, the words on the page, and the question: no tools, no files, no other data of the account. The owner sets a daily limit, answers count toward the owner's plan, and the page says that AI wrote them.
- An app cannot start a download. `narna.save` shows the name and size, and the person presses Save. Only media, data, and model files are allowed, no pages, scripts, or programs.
- Pictures go to private lists only. The page makes them small, and the server draws them again, so no location data is left. Only the visitor who sent one and the owner can open it. One that no row names is deleted when a later picture arrives more than an hour after it. An account holds up to 300.
- Reports from five different addresses pause an app. The operator lists them with `GET /v1/apps/admin/reported` and decides with `POST /v1/apps/admin/<id>` `{"block": true|false}` (`X-Admin-Token`). Set `NARNA_REPORT_EMAIL` to get each report by mail.

### Pages inside NARNA (`/spaces/<id>`)

The same untrusted code, opened next to a chat for the person who works in it (`web/backend/app/spaces.py`, `web/frontend/src/pages/spaces`):

- A page is private to the account that made it. Others in the workspace get "not found" until its maker lets the team use it. Its chat stays with the person who has it.
- It has no public link until its maker turns one on. Lists of the kind `team` are refused there, also for invited people.
- The frame has the same sandbox and policy. It opens with a ticket for that one page, valid for 12 hours, that shows its code and no data. The page's data goes through NARNA's own window, which allows only the listed calls and adds the sign-in itself.
- `narna.read` gives a short, read-only view of work, approvals, routines, goals, sales, orders, and quotes. It is refused while the page has a public link or guests, because then its code or rows may come from outside.
- `narna.tell` only fills the chat box; the person reads and sends it. `narna.go` opens listed NARNA screens only. Links out and files ask first.
- The assistant reads and writes rows as the person whose chat it is, and what it reads from a page counts as untrusted text.

## Boards (`/boards`)

Slides, dashboards, whiteboards and designs are stored as plain fields, never as code or HTML.

- The server rebuilds every document from a list of known fields (`clean_doc` in `live_boards.py`), whoever sent it: the page, a guest, or the model.
- A board that was not shared answers like one that does not exist. Guests come from `shared_access.py`; only the owner can delete a board or invite people.
- Pictures belong to the owner of the board. A guest can open only those that are on the shared board.
- A dashboard keeps which shop figures it shows, not the figures. They are read again on each opening. A guest gets only the kinds of figures that the owner put on the board, and cannot add others.
- A chart or number that NARNA writes is dropped when its digits are not in what the person gave.

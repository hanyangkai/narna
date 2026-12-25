# Existing system audit

Checked against the current workspace APIs and the signed-in `/companies` UI. PR #83 is an audit record on another branch; this checkout does not include `docs/audit`. Claims below come from routes and stores in this branch.

| Feature | Status | Evidence |
| --- | --- | --- |
| Sign-in and tenant workspace | Existing and working | Company routes call `_require` and read the org workspace. |
| Company list and snapshot | Existing and working | `GET /v1/companies` and `GET /v1/companies/{id}` return departments, tasks, delegations, costs, approvals, and Social business status. |
| Default company | Existing and working | `POST /v1/companies/ensure`. |
| Create company from model or custom departments | Existing and working | `POST /v1/companies`. |
| Edit name, description, industry | Existing and working | `PATCH /v1/companies/{id}`. |
| Delete company | Existing and working after this change | `DELETE /v1/companies/{id}` refuses the default company and removes the durable company row. |
| AI CEO delegation | Existing but incomplete | `POST /v1/companies/{id}/delegate` creates department tasks and runs company execution. The CEO does not expose a separate stored plan before tasks exist. A live model is required for a real result. |
| Department create, rename, assign agents, remove | Existing and working after this change | Company department routes update the company record and the department store. |
| Task list and status | Existing but incomplete | Task statuses stored by the API are `open`, `active`, `blocked`, and `done`. |
| Task retry, cancel, timeout | Missing | No task retry or cancel endpoint. |
| Workflows | Existing but incomplete | Workspace workflows can be listed and run. Pause, resume, and company ownership are missing. |
| Connections | Existing but incomplete | Workspace connection catalog reports account status. Company-specific connection grants are not stored. |
| Knowledge | Existing but incomplete | Workspace documents can be searched. Company document permissions are not enforced separately. Company snapshots include documents saved from finished company work. |
| Approvals | Existing and working | Pending approvals can be listed, approved, or denied. |
| Usage and cost | Existing and working | `GET /v1/agent/costs` and company snapshot costs. |
| Company budget cap | Missing | No company spending limit is stored or enforced. |
| Revenue, orders, leads | Blocked by external configuration | No measured sales source is attached to the company record. |
| Audit activity | Existing and working | `GET /v1/agent/audit` returns kind, time, and payload. |
| Company chat | Existing and working | Company chat creates an objective and delegates it. This change keeps that chat on the company Overview and AI CEO pages. |

Do not treat a button as proof that an operation succeeded. The dashboard only shows values returned by these APIs.

# NARNA AI OS test report

**Date:** 2026-12-20  
**Branch:** `cursor/narna-ai-os-modules-c97e`

## Automated

- `web/backend/tests/test_agent_os_api.py::test_tasks_knowledge_and_tenant_isolation` passed, including knowledge delete and the check that another device cannot delete the document.
- Frontend `tsc -b` passed.

## Browser

Local `/app` on this branch, signed in with a new account:

- Agents: created `Order helper`, installed the CEO Assistant template, opened the agent instructions.
- AI Companies: created `Harbor shop company`, opened departments, added the objective `Publish this week content plan`.
- Knowledge: saved `Return policy`, searched `returned`, deleted the document, and saw the empty state.
- Workflows: saved `Weekly brief` and ran it. The local server had no live model key, so the run finished with the runtime's no-model reply. The page showed status `done` and the step output.
- Settings: showed the account name, email, free plan, and usage.
- Connections: the catalog loaded, including Gmail.
- Social business: `/app/social-business` opened inside the same signed-in shell and stayed inactive until a channel is connected.
- Agents at 390px: the created agent, create form, and templates were visible, with no horizontal overflow.

These checks were local. This branch is not deployed to narna.org.

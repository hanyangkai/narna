# NARNA security architecture

**Date:** 2026-12-20

- `/app` uses the existing account API key. Social business does not introduce a second sign-in.
- Module reads and writes go through the current permission checks: `workspace.read`, `workspace.write`, `knowledge.write`, and `agent.control`.
- Knowledge delete checks that the caller can read the document before removing it.
- Connector tokens stay in the encrypted account store and are omitted from catalog responses.
- Settings does not display provider secrets.
- A connector without operator credentials stays blocked. The UI must show that blocked state.
- Workflow approval nodes create an approval record and stop with `waiting_approval`.
- Tenant isolation for knowledge is covered by the existing device and organization checks, including the delete test.

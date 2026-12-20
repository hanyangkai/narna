# NARNA operations

**Updated:** 2026-12-20

## Local checks for this slice

```bash
python3 -m unittest tests.test_agent_os tests.test_agent_os_remaining tests.test_desktop_os -v
cd web/backend && python3 -m pytest tests/test_agent_os_api.py tests/test_agent_workspace.py -q
cd web/frontend && npm run build
```

## Run the surfaces

Cloud API, from `web/backend`:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Web UI, from `web/frontend`:

```bash
npm run dev
```

Desktop:

```bash
narna desktop
```

## Data locations

- Cloud tenant files: `UAP_TENANT_ROOT` or `.uap/tenants/<tenant>/`
- Sessions: `<workspace>/.uap/agent-sessions/*.json`
- Skills: `<workspace>/.uap/skills/`
- Members: `<workspace>/.uap/org-members.json`
- Joined devices: `<tenant-root>/member-bindings.json`
- Cost ledger: `<workspace>/.uap/cost-ledger.jsonl`
- Desktop default home: `~/.narna`

## Recovery

- Session files are independent JSON documents. A corrupt file is skipped by list and can be removed.
- Deleting a conversation is a file delete. Restore only from backup if one exists.
- Template install is idempotent. Reinstall does not create a second skill for the same template.
- Policy and decision evaluate now write into the tenant workspace. Older evaluate artifacts may still sit in the process working directory from before this change.

## Deploy notes

No migration is required. Existing session files without a `title` still list, using the first user message. Existing APIs `POST /v1/agent/ask` and `GET /v1/agent/sessions/{id}` stay compatible.

## Known operational limits

- Stop requests a server cancel for that Ask turn. The browser also aborts its own fetch.
- A background workforce run keeps going after the start request returns. Poll the run and cancel it from the business workspace.
- OAuth connect needs the provider client id, secret, and `UAP_OAUTH_REDIRECT`. The callback stores the returned token in that tenant workspace.
- `POST /v1/agent/integrations/{id}/sync` runs only when that connector has a stored token. `UAP_CONNECTOR_API_BASE` overrides the provider URL for tests.
- Sheets and Docs sync need `spreadsheetId` or `documentId` in connector settings. Salesforce sync needs `instanceUrl`.
- Knowledge search uses a provider embedding when `UAP_EMBEDDING_URL`, or an OpenAI or Gemini key, is configured. Otherwise it uses the local hashed vector.
- `GET /v1/agent/organizations` lists organizations for the current device. `POST /v1/agent/organizations/active` switches the active organization.
- `UAP_FALLBACK_PROVIDERS` lists providers the router may try after the primary provider fails. A fallback is used only when that provider is configured.
- Cloud CI on main has had unrelated failures in older quota and well-known-key tests. Recheck those separately from this slice.

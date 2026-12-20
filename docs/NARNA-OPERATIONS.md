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

- Stopping Ask in the browser does not cancel the server turn.
- Long Ask calls still depend on the HTTP request staying open.
- Cloud CI on main has had unrelated failures in older quota and well-known-key tests. Recheck those separately from this slice.

# NARNA functional audit

This folder is the acceptance record for the audited branch. A feature is verified only when `results.json` says so and the evidence files support that status.

## Rerun

```bash
python3 docs/audit/tools/api_audit.py
python3 docs/audit/tools/ui_audit.py
python3 docs/audit/tools/prod_probe.py
python3 docs/audit/tools/build_registry.py
```

The API and UI scripts expect the local app and API to be running. They write evidence under `docs/audit/evidence/` and do not print API keys.

## Quality Center

Route: `/admin/quality`

The page reads `GET /v1/quality/summary`. That endpoint returns 404 unless `NARNA_QUALITY_TOKEN` is set and the request sends the same value in `X-Narna-Quality-Token`.

The customer workspace does not link to this page.

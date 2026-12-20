# Hybrid AI Company Implementation Status

Updated: 2026-12-20

## Audit summary

Reusable: tenant workspaces, NarnaAgent, skills, departments, goals, tasks, workforce, approvals, cost ledger, Shop.

Missing before this slice: company template, company instance, org chart UI, Hire/Build landing.

## Shipped

- `/companies`, `/companies/build`, `/companies/:templateId`, `/companies/mine`
- `/company`, `/company/org`, `/company/ceo`
- Web app shell for Hire / Build / Command Center / Organization / AI CEO
- Desktop AI Company tab with the same local company APIs
- Command Center with real department, task, approval, and workspace cost data
- Organization chart without exposing internal skill ids
- AI CEO workspace that records an objective, department tasks, and workforce evidence
- Public marketing landing unchanged; company UI is not placed on the website home page
- `GET /v1/company-templates`
- `POST/GET/PATCH /v1/companies`
- objectives + delegate APIs
- Existing `/ask`, `/work`, `/studio`, `/govern`, `/shop` unchanged in behavior

## Not claimed

- Open marketplace
- Six fully working companies
- Fabricated performance dashboards
- Automatic migration of existing users

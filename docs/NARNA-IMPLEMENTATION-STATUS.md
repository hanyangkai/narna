# Hybrid AI Company Implementation Status

Updated: 2026-12-20

## Audit summary

Reusable: tenant workspaces, NarnaAgent, skills, departments, goals, tasks, workforce, approvals, cost ledger, Shop.

Missing before this slice: company template, company instance, org chart UI, Hire/Build landing.

## Shipped

- AI Company, social platform, and helper agents live in the same `/shop` app
- `/companies` and `/company` redirect into that app
- Desktop AI Company tab with the same local company APIs
- Command Center with real department, task, approval, and workspace cost data
- Organization chart without exposing internal skill ids
- AI CEO workspace that records an objective, department tasks, and workforce evidence
- Public marketing landing unchanged; company UI is not placed on the website home page
- `GET /v1/company-templates`
- `POST/GET/PATCH /v1/companies`
- objectives + delegate APIs
- Existing Ask, Work, Studio, and Govern stay available. `/shop` is the unified NARNA app.

## Not claimed

- Open marketplace
- Six fully working companies
- Fabricated performance dashboards
- Automatic migration of existing users

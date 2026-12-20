# AI Company and Agent test report

## Agents

| ID | Check | Status | Evidence |
| --- | --- | --- | --- |
| AGENT-001 | Create | VERIFIED | API and UI |
| AGENT-002 | Configure | PARTIAL | Profile is read-only |
| AGENT-003 | Delete | VERIFIED | UI delete removed the agent |
| AGENT-004 | Templates | PARTIAL | Listed, install not executed |
| AGENT-010 | Execute | PARTIAL | Production skill Ask returned pong. Local fallback. |
| AGENT-013 | Version | NOT_IMPLEMENTED | No version control |

The agent profile showed instructions and Delete agent. It did not offer edit, tools, knowledge attachment, permissions, or versions. Local agent chat showed Send disabled.

## Companies

| ID | Check | Status | Evidence |
| --- | --- | --- | --- |
| COMPANY-001 | Create | VERIFIED | API and UI |
| COMPANY-002 | Edit | PARTIAL | API rename worked. UI missing. |
| COMPANY-003 | Delete | NOT_IMPLEMENTED | DELETE returned 405 |
| COMPANY-004 | Departments | PARTIAL | All custom heads were Operations Manager |
| COMPANY-005 | Templates | PARTIAL | Listed. Deploy not executed. |
| COMPANY-006 | Objectives | VERIFIED | API and UI |
| COMPANY-007 | Delegation | PARTIAL | Tasks created. Production workforce produced model text. Department tasks stayed open. |
| COMPANY-008 | AI CEO | PARTIAL | Workforce roles ran. Department agents were not shown as the executors. |
| COMPANY-013 | Reports | NOT_IMPLEMENTED | No report control |

Screenshot `ui_company_objective.png` shows Marketing, Sales, and Operations, each assigned Operations Manager, and the objective left `open`.

## Business acceptance

Creating a company and an objective works. A production delegation can start a workforce run that returns model text. That is not yet a completed company operating cycle: department tasks remained open, the company page did not show a finished report, and local runs finished `done` with fallback text.

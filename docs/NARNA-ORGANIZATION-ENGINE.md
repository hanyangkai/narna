# Organization Engine

A company instance stores:

- AI CEO assignment
- Departments linked to existing `DepartmentStore` rows
- Agent assignments (`skillId` + department)
- Reporting lines from specialist assignments to the CEO assignment

`/company/org` renders the live chart from `GET /v1/companies/{id}`.

Departments remain editable through the existing department APIs. Company snapshot re-reads department agent ids so the chart stays tied to persisted data.

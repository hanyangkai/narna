# AI CEO and Delegation

The AI CEO workspace is `/company/ceo`.

1. The user writes an objective.
2. `POST /v1/companies/{id}/objectives` stores it on the instance.
3. `POST /v1/companies/{id}/delegate` creates one task per department and, by default, starts a background `WorkforceStore` run on the existing agent runtime.

The CEO cannot grant itself permissions, raise budgets, or mark work done without task or workforce evidence. Public posts, customer messages, and spend stay behind existing approval policy.

Workforce specialists still use the current supervisor roles (research, strategy, finance, marketing). Department tasks provide company-level traceability to the originating objective.

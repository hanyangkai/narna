# Functional implementation

The directory lists real companies, supports search and model filter, opens the company workspace, edits the company name, and deletes a non-default company after confirmation.

The company workspace keeps the existing company chat on every company section. Sending a message still creates an objective and starts CEO delegation. The page stays on the company instead of leaving for `/chat`.

Organization can add a department, assign an existing workspace agent, set a lead, and remove a department. Deleting a company does not delete installed workspace agents.

Unavailable operations are labeled in the screen that would otherwise offer them: task retry and cancel, workflow pause, company budget cap, company avatar, and sales metrics.

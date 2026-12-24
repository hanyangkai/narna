import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useT } from "../../i18n";
import { CompanySocialConnect } from "./CompanySocialConnect";
import {
  createAgentTask,
  createCompanyDepartment,
  decideApproval,
  deleteCompany,
  deleteCompanyDepartment,
  deployCompany,
  fetchAudit,
  fetchConnectCatalog,
  fetchCosts,
  listAgentSkills,
  listApprovals,
  listKnowledgeDocs,
  createWorkflow,
  listWorkflows,
  runWorkflow,
  updateAgentTask,
  updateCompany,
  updateCompanyDepartment,
  type CompanySnapshot,
  type CompanyTemplate,
  type ConnectConnector,
  type WorkflowRecord,
} from "../../api";

export const COMPANY_SECTIONS = [
  ["overview", "company.overview"],
  ["ceo", "company.ceo"],
  ["organization", "company.organization"],
  ["tasks", "company.tasks"],
  ["workflows", "company.routines"],
  ["connections", "company.connections"],
  ["knowledge", "company.knowledge"],
  ["performance", "company.performance"],
  ["budget", "company.budget"],
  ["settings", "company.settings"],
] as const;

export type CompanySection = (typeof COMPANY_SECTIONS)[number][0];

const TASK_COLUMNS = [
  ["open", "Open"],
  ["active", "Active"],
  ["blocked", "Blocked"],
  ["done", "Done"],
] as const;

function paneError(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail;
  } catch {
    return raw;
  }
  return raw || "The request failed.";
}

function modelName(company: CompanySnapshot, templates: CompanyTemplate[]): string {
  if (company.custom || company.templateId === "custom") return "Custom company";
  return templates.find((row) => row.templateId === company.templateId)?.name || company.templateId || "Company model";
}

function agentCount(company: CompanySnapshot): number {
  const ids = new Set<string>();
  if (company.ceo?.skillId) ids.add(company.ceo.skillId);
  for (const department of company.departments || []) {
    for (const agent of department.agents || []) ids.add(agent.skillId);
    for (const skillId of department.agentIds || []) ids.add(skillId);
  }
  return ids.size;
}

function departmentStatus(company: CompanySnapshot, departmentId: string, agentIds: string[]): string {
  const tasks = (company.tasks || []).filter((task) => agentIds.includes(String(task.assignee || "")) || task.title.startsWith(`${(company.departments || []).find((row) => row.departmentId === departmentId)?.name || ""}:`));
  if (tasks.some((task) => task.status === "blocked")) return "Review";
  if (tasks.some((task) => task.status === "open" || task.status === "active")) return "Working";
  if (tasks.some((task) => task.status === "done")) return "Done";
  return agentIds.length ? "Idle" : "Unstaffed";
}

function activeTaskCount(company: CompanySnapshot): number | "Not available" {
  if (!company.tasks) return company.openTaskCount ?? "Not available";
  return company.tasks.filter((task) => task.status === "open" || task.status === "active").length;
}

function latestActivity(company: CompanySnapshot): string {
  const delegation = company.delegations?.[0];
  if (!delegation) return "No delegated work yet";
  return `Latest CEO run: ${delegation.status || "delegated"}`;
}

export function CompanyDirectory({
  apiKey,
  companies,
  templates,
  onOpen,
  onCreated,
  onChanged,
}: {
  apiKey: string;
  companies: CompanySnapshot[];
  templates: CompanyTemplate[];
  onOpen: (id: string) => void;
  onCreated: (company: CompanySnapshot) => void;
  onChanged: () => void;
}) {
  const t = useT();
  const [query, setQuery] = useState("");
  const [model, setModel] = useState("all");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [departments, setDepartments] = useState("Marketing, Sales, Operations");
  const [editing, setEditing] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [pendingDelete, setPendingDelete] = useState<CompanySnapshot | null>(null);

  const models = useMemo(() => ["all", ...new Set(companies.map((company) => modelName(company, templates)))], [companies, templates]);
  const visible = companies.filter((company) => {
    const haystack = `${company.name} ${company.about || ""} ${modelName(company, templates)}`.toLowerCase();
    if (query.trim() && !haystack.includes(query.trim().toLowerCase())) return false;
    if (model !== "all" && modelName(company, templates) !== model) return false;
    return true;
  });

  const createCustom = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const company = await deployCompany({
        name: name.trim(),
        about: about.trim(),
        departments: departments.split(",").map((item) => item.trim()).filter(Boolean),
      }, apiKey);
      setName("");
      setAbout("");
      onCreated(company);
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-panel"><div className="app-panel-inner app-panel-wide">
      <div className="app-dash-head app-company-list-head">
        <div className="app-company-toolbar">
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search companies" aria-label="Search companies" />
          <select value={model} onChange={(event) => setModel(event.target.value)} aria-label="Filter by company model">
            {models.map((item) => <option key={item} value={item}>{item === "all" ? "All models" : item}</option>)}
          </select>
        </div>
      </div>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {visible.length === 0 && <p className="app-muted">{companies.length === 0 ? "The default AI Growth Company appears here after sign-in." : "No company matches this search."}</p>}
      <ul className="app-company-grid">
        {visible.map((company) => {
          const status = (company.status || "deployed").toLowerCase();
          const live = status === "deployed" || status === "live" || status === "active";
          return (
          <li key={company.companyId}>
            <article className="app-company-card">
              <button type="button" className="app-dash-company" onClick={() => onOpen(company.companyId)}>
                <div className="app-dash-company-top">
                  <strong>{company.name}</strong>
                  <span className={`app-dash-pill${live ? " is-live" : ""}`}>{status}</span>
                </div>
                <p className="app-muted">{company.about || "No company description yet."}</p>
                <p className="app-muted">{modelName(company, templates)}{company.default ? " · Default" : ""}</p>
                <dl className="app-dash-metrics">
                  <div><dt>CEO</dt><dd>{company.ceo?.name || "Not assigned"}</dd></div>
                  <div><dt>Agents</dt><dd>{agentCount(company)}</dd></div>
                  <div><dt>Departments</dt><dd>{(company.departments || []).length}</dd></div>
                  <div><dt>Open tasks</dt><dd>{activeTaskCount(company)}</dd></div>
                </dl>
                <p className="app-muted">{latestActivity(company)}</p>
              </button>
              <div className="app-card-actions">
                <button type="button" className="app-card-action app-card-action-primary" onClick={() => onOpen(company.companyId)}>Open dashboard</button>
                <button type="button" className="app-card-action app-card-action-ghost" onClick={() => { setEditing(company.companyId); setEditName(company.name); }}>Edit</button>
                <button type="button" className="app-card-action app-card-action-danger" disabled={Boolean(company.default)} onClick={() => setPendingDelete(company)}>
                  {company.default ? "Default company stays" : "Delete"}
                </button>
              </div>
              {editing === company.companyId && (
                <form className="app-form" onSubmit={(event) => {
                  event.preventDefault();
                  setBusy(true);
                  setError(null);
                  void updateCompany(company.companyId, { name: editName.trim() }, apiKey)
                    .then(() => { setEditing(null); onChanged(); })
                    .catch((err) => setError(paneError(err)))
                    .finally(() => setBusy(false));
                }}>
                  <label>Company name<input value={editName} onChange={(event) => setEditName(event.target.value)} required /></label>
                  <button type="submit" className="app-card-action app-card-action-primary" disabled={busy}>Save name</button>
                </form>
              )}
            </article>
          </li>
          );
        })}
      </ul>

      {pendingDelete && (
        <div className="app-dialog-backdrop" role="presentation">
          <div className="app-dialog" role="dialog" aria-labelledby="delete-company-title">
            <h2 id="delete-company-title">Delete {pendingDelete.name}?</h2>
            <p>This removes the company record. Department agents installed in the workspace are kept.</p>
            <div className="app-dialog-actions">
              <button type="button" onClick={() => setPendingDelete(null)}>Cancel</button>
              <button type="button" className="app-primary app-danger" disabled={busy} onClick={() => {
                setBusy(true);
                setError(null);
                void deleteCompany(pendingDelete.companyId, apiKey)
                  .then(() => { setPendingDelete(null); onChanged(); })
                  .catch((err) => setError(paneError(err)))
                  .finally(() => setBusy(false));
              }}>Delete company</button>
            </div>
          </div>
        </div>
      )}

      <h2>{t("company.create")}</h2>
      <form className="app-form" onSubmit={(event) => void createCustom(event)}>
        <label>{t("company.name")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>{t("company.mission")}<textarea value={about} onChange={(event) => setAbout(event.target.value)} rows={3} /></label>
        <label>{t("company.departments")}<input value={departments} onChange={(event) => setDepartments(event.target.value)} /></label>
        <button type="submit" className="app-card-action app-card-action-primary" disabled={busy}>{t("company.createCompany")}</button>
      </form>

      <h2>{t("company.models")}</h2>
      <ul className="app-cards">
        {templates.map((template) => (
          <li key={template.templateId}>
            <strong>{template.name}</strong>
            <span>{template.summary}</span>
            <button type="button" className="app-card-action app-card-action-primary" disabled={!template.deployable || busy} onClick={() => {
              setBusy(true);
              setError(null);
              void deployCompany({ templateId: template.templateId, name: template.name }, apiKey)
                .then(onCreated)
                .catch((err) => setError(paneError(err)))
                .finally(() => setBusy(false));
            }}>{template.deployable ? t("company.createFromModel") : template.blockedReason || t("company.unavailable")}</button>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

export function CompanyCommand({
  apiKey,
  company,
  companies,
  section,
  liveAvailable,
  onSection,
  onSwitch,
  onCompany,
}: {
  apiKey: string;
  company: CompanySnapshot;
  companies: CompanySnapshot[];
  section: CompanySection;
  liveAvailable: boolean;
  onSection: (section: CompanySection) => void;
  onSwitch: (companyId: string) => void;
  onCompany: (company: CompanySnapshot) => void;
}) {
  const t = useT();
  const [error, setError] = useState<string | null>(null);
  const latest = company.delegations?.[0];
  const working = activeTaskCount(company) !== "Not available" && activeTaskCount(company) !== 0 || latest?.status === "running" || latest?.status === "delegated";

  return (
    <div className="app-company-shell">
      <header className="app-company-header">
        <div className="app-company-identity">
          <span className="app-company-avatar" aria-hidden="true">{(company.name || "C").slice(0, 1)}</span>
          <div>
            <p className="app-kicker">{t("company.kicker")}</p>
            <h2>{company.name}</h2>
            <p className="app-muted">{company.ceo?.name || "AI CEO"} · {latest?.status === "blocked" || latest?.status === "failed" ? "Blocked" : working ? "Working" : company.status || "Ready"}</p>
          </div>
        </div>
        <div className="app-company-header-actions">
          <select aria-label={t("company.switch")} value={company.companyId} onChange={(event) => onSwitch(event.target.value)}>
            {companies.map((row) => <option key={row.companyId} value={row.companyId}>{row.name}</option>)}
          </select>
          <button type="button" className="app-card-action" onClick={() => onSection("ceo")}>{t("company.commandCeo")}</button>
        </div>
      </header>
      <nav className="app-company-nav" aria-label="Company">
        {COMPANY_SECTIONS.map(([id, label]) => (
          <button key={id} type="button" className={section === id ? "active" : ""} onClick={() => onSection(id)}>
            {t(label)}
            {id === "workflows" ? <span className="app-muted"> · {t("company.professional")}</span> : null}
          </button>
        ))}
      </nav>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {section === "overview" && <Overview company={company} apiKey={apiKey} onError={setError} onCompany={onCompany} />}
      {section === "ceo" && <CeoDesk company={company} liveAvailable={liveAvailable} />}
      {section === "organization" && <Organization apiKey={apiKey} company={company} onCompany={onCompany} onError={setError} />}
      {section === "tasks" && <TasksBoard apiKey={apiKey} company={company} onCompany={onCompany} onError={setError} />}
      {section === "workflows" && <CompanyWorkflows apiKey={apiKey} onError={setError} />}
      {section === "connections" && <CompanyConnections apiKey={apiKey} company={company} onError={setError} />}
      {section === "knowledge" && <CompanyKnowledge apiKey={apiKey} company={company} onError={setError} />}
      {section === "performance" && <Performance company={company} />}
      {section === "budget" && <Budget apiKey={apiKey} company={company} onError={setError} />}
      {section === "settings" && <CompanySettings apiKey={apiKey} company={company} onCompany={onCompany} onError={setError} />}
    </div>
  );
}

function Overview({
  company,
  apiKey,
  onError,
  onCompany,
}: {
  company: CompanySnapshot;
  apiKey: string;
  onError: (value: string | null) => void;
  onCompany: (company: CompanySnapshot) => void;
}) {
  const t = useT();
  const [events, setEvents] = useState<Array<{ eventId: string; kind: string; ts?: string; payload?: Record<string, unknown> }>>([]);
  const [approvals, setApprovals] = useState<Array<{ approvalId: string; tool: string; status: string; reason?: string }>>([]);

  useEffect(() => {
    fetchAudit(apiKey).then((data) => {
      const rows = (data.events || []).filter((event) => {
        const payloadId = event.payload?.companyId;
        return !payloadId || payloadId === company.companyId || String(event.kind || "").startsWith("company.");
      });
      setEvents(rows.slice(-8).reverse());
    }).catch((err) => onError(paneError(err)));
    listApprovals(apiKey).then(setApprovals).catch((err) => onError(paneError(err)));
  }, [apiKey, company.companyId, company.updatedAt, onError]);

  const tasks = company.tasks || [];
  return (
    <div className="app-company-body">
      <section>
        <h3>{t("company.summary")}</h3>
        <p>{company.about || "No business description yet."}</p>
        <div className="app-dash-kpis">
          <div className="app-dash-kpi"><span>AI CEO</span><strong>{company.ceo?.name || "Not assigned"}</strong></div>
          <div className="app-dash-kpi"><span>Agents</span><strong>{agentCount(company)}</strong></div>
          <div className="app-dash-kpi"><span>Departments</span><strong>{(company.departments || []).length}</strong></div>
          <div className="app-dash-kpi"><span>Open tasks</span><strong>{tasks.filter((task) => task.status === "open" || task.status === "active").length}</strong></div>
          <div className="app-dash-kpi"><span>Blocked tasks</span><strong>{tasks.filter((task) => task.status === "blocked").length}</strong></div>
          <div className="app-dash-kpi"><span>Pending approvals</span><strong>{approvals.length}</strong></div>
          <div className="app-dash-kpi"><span>Estimated cost</span><strong>{typeof company.costs?.estimatedUsd === "number" ? `$${company.costs.estimatedUsd.toFixed(2)}` : "Not available"}</strong></div>
        </div>
      </section>
      <section>
        <h3>{t("company.objectives")}</h3>
        {(company.objectives || []).length === 0 && <p className="app-muted">No objectives yet. Give the AI CEO a request in the chat below.</p>}
        <ul className="app-plain-list">
          {(company.objectives || []).slice(0, 6).map((objective) => (
            <li key={objective.objectiveId}><strong>{objective.title}</strong><span>{objective.status || "open"} · Progress is the stored objective status</span></li>
          ))}
        </ul>
      </section>
      <section>
        <h3>{t("company.departmentStatus")}</h3>
        <ul className="app-plain-list">
          {(company.departments || []).map((department) => {
            const ids = department.agentIds || (department.agents || []).map((agent) => agent.skillId);
            const lead = (department.agents || []).find((agent) => agent.skillId === department.headSkillId)?.name;
            return (
              <li key={department.departmentId}>
                <strong>{department.name}</strong>
                <span>{(department.agents || []).length} agents · {departmentStatus(company, department.departmentId, ids)}{lead ? ` · Lead ${lead}` : ""}</span>
                {(department.availableRoles || []).length > 0 && (
                  <span>{department.availableRoles?.map((role) => `${role.name}: ${t("company.canAdd")}`).join(" · ")}</span>
                )}
              </li>
            );
          })}
        </ul>
      </section>
      <section>
        <h3>{t("company.approvals")}</h3>
        {approvals.length === 0 && <p className="app-muted">No actions are waiting for approval.</p>}
        <ul className="app-plain-list">
          {approvals.map((approval) => (
            <li key={approval.approvalId}>
              <strong>{approval.tool}</strong>
              <span>{approval.reason || approval.status}</span>
              <div className="app-card-actions">
                <button type="button" className="app-card-action" onClick={() => {
                  void decideApproval(approval.approvalId, "approve", apiKey)
                    .then(() => listApprovals(apiKey).then(setApprovals))
                    .catch((err) => onError(paneError(err)));
                }}>Approve</button>
                <button type="button" className="app-card-action" onClick={() => {
                  void decideApproval(approval.approvalId, "deny", apiKey)
                    .then(() => listApprovals(apiKey).then(setApprovals))
                    .catch((err) => onError(paneError(err)));
                }}>Deny</button>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>{t("company.activity")}</h3>
        {events.length === 0 && <p className="app-muted">No audit events recorded yet.</p>}
        <ul className="app-plain-list">
          {events.map((event) => (
            <li key={event.eventId}><strong>{event.kind}</strong><span>{event.ts || "Time not recorded"}</span></li>
          ))}
        </ul>
      </section>
      <p className="app-muted">Use the chat under this dashboard to give the AI CEO an objective. The CEO creates department tasks and the result stays on this company.</p>
      <button type="button" className="app-card-action" onClick={() => onCompany(company)}>Refresh company</button>
    </div>
  );
}

function CeoDesk({ company, liveAvailable }: { company: CompanySnapshot; liveAvailable: boolean }) {
  const t = useT();
  const latest = company.delegations?.[0];
  return (
    <div className="app-company-body">
      <h3>{t("company.ceoCommand")}</h3>
      <p className="app-muted">Chat below sends the request to this company. The CEO records an objective, creates one task per department, and runs department agents. A created task is not treated as finished work.</p>
      {!liveAvailable && <p className="app-error-inline" role="status">No live model is configured, so the CEO cannot execute a new request until a model is available.</p>}
      <p><strong>Current CEO:</strong> {company.ceo?.name || "Not assigned"}</p>
      <h3>{t("company.latest")}</h3>
      {!latest && <p className="app-muted">The CEO has not delegated work yet.</p>}
      {latest && (
        <>
          <p>Status: {latest.status || "delegated"}</p>
          {latest.blockedReason && <p className="app-error-inline">{latest.blockedReason}</p>}
          <ul className="app-plain-list">
            {(latest.outputs || []).map((output, index) => (
              <li key={`${output.role || "output"}-${index}`}>
                <strong>{output.title || output.role || "Agent"}</strong>
                <span>{output.blockedReason || (latest.status === "blocked" || latest.status === "failed" ? "No completed result stored" : output.answer || "No result stored")}</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <h3>{t("company.departmentTasks")}</h3>
      {(company.tasks || []).length === 0 && <p className="app-muted">No company tasks yet.</p>}
      <ul className="app-plain-list">
        {(company.tasks || []).slice(0, 12).map((task) => (
          <li key={task.taskId}><strong>{task.title}</strong><span>{task.status}{task.assignee ? ` · ${task.assignee}` : ""}</span></li>
        ))}
      </ul>
    </div>
  );
}

function Organization({
  apiKey,
  company,
  onCompany,
  onError,
}: {
  apiKey: string;
  company: CompanySnapshot;
  onCompany: (company: CompanySnapshot) => void;
  onError: (value: string | null) => void;
}) {
  const t = useT();
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listAgentSkills(apiKey).then((rows) => setSkills(rows.map((row) => ({ skillId: row.skillId, name: row.name })))).catch((err) => onError(paneError(err)));
  }, [apiKey, onError]);

  const save = (departmentId: string, body: { name?: string; agentIds?: string[]; headSkillId?: string }) => {
    setBusy(true);
    onError(null);
    void updateCompanyDepartment(company.companyId, departmentId, body, apiKey)
      .then(onCompany)
      .catch((err) => onError(paneError(err)))
      .finally(() => setBusy(false));
  };

  return (
    <div className="app-company-body">
      <h3>{t("company.organization")}</h3>
      <p className="app-muted">Company → AI CEO → departments → assigned agents. Assigning an existing workspace agent does not create a second agent.</p>
      <div className="app-org-ceo">
        <strong>{company.ceo?.name || "AI CEO"}</strong>
        <span>{company.ceo?.skillId || "No CEO skill stored"}</span>
      </div>
      {(company.departments || []).map((department) => {
        const assigned = department.agentIds || [];
        return (
          <section key={department.departmentId} className="app-org-dept">
            <div className="app-dash-company-top">
              <label>Department name
                <input
                  defaultValue={department.name}
                  disabled={busy}
                  onBlur={(event) => {
                    const next = event.target.value.trim();
                    if (!next || next === department.name) return;
                    save(department.departmentId, { name: next });
                  }}
                />
              </label>
              <button type="button" className="app-card-action" disabled={busy} onClick={() => {
                if (!window.confirm(`Remove ${department.name} from this company?`)) return;
                setBusy(true);
                void deleteCompanyDepartment(company.companyId, department.departmentId, apiKey)
                  .then(onCompany)
                  .catch((err) => onError(paneError(err)))
                  .finally(() => setBusy(false));
              }}>Remove department</button>
            </div>
            <label>Lead agent
              <select aria-label={`${department.name} lead agent`} value={department.headSkillId || ""} disabled={busy} onChange={(event) => save(department.departmentId, { headSkillId: event.target.value })}>
                <option value="">No lead</option>
                {skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
              </select>
            </label>
            <ul className="app-plain-list">
              {(department.agents || []).map((agent) => (
                <li key={agent.skillId}>
                  <strong>{agent.name}</strong>
                  <span>{agent.skillId === department.headSkillId ? "Lead" : "Agent"}</span>
                  <button type="button" className="app-card-action" disabled={busy} onClick={() => save(department.departmentId, { agentIds: assigned.filter((id) => id !== agent.skillId) })}>Remove from department</button>
                </li>
              ))}
            </ul>
            <label>Add existing agent
              <select aria-label={`Add agent to ${department.name}`} defaultValue="" disabled={busy} onChange={(event) => {
                const skillId = event.target.value;
                event.target.value = "";
                if (!skillId || assigned.includes(skillId)) return;
                save(department.departmentId, { agentIds: [...assigned, skillId] });
              }}>
                <option value="">Choose an agent</option>
                {skills.filter((skill) => !assigned.includes(skill.skillId)).map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
              </select>
            </label>
          </section>
        );
      })}
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        if (!name.trim()) return;
        setBusy(true);
        onError(null);
        void createCompanyDepartment(company.companyId, name.trim(), apiKey)
          .then((next) => { setName(""); onCompany(next); })
          .catch((err) => onError(paneError(err)))
          .finally(() => setBusy(false));
      }}>
        <label>New department<input value={name} onChange={(event) => setName(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Add department</button>
      </form>
    </div>
  );
}

function TasksBoard({
  apiKey,
  company,
  onCompany,
  onError,
}: {
  apiKey: string;
  company: CompanySnapshot;
  onCompany: (company: CompanySnapshot) => void;
  onError: (value: string | null) => void;
}) {
  const t = useT();
  const [title, setTitle] = useState("");
  const [query, setQuery] = useState("");
  const tasks = (company.tasks || []).filter((task) => !query.trim() || task.title.toLowerCase().includes(query.trim().toLowerCase()));

  const move = (taskId: string, status: string) => {
    onError(null);
    void updateAgentTask(taskId, { status }, apiKey)
      .then(() => onCompany(company))
      .catch((err) => onError(paneError(err)));
  };

  return (
    <div className="app-company-body">
      <h3>{t("company.tasksProjects")}</h3>
      <p className="app-muted">This board shows tasks created by company delegations. Stored statuses are open, active, blocked, and done. Queued, timed out, and cancelled are not stored by the task API.</p>
      <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search tasks" aria-label="Search tasks" />
      <div className="app-kanban">
        {TASK_COLUMNS.map(([status, label]) => (
          <section key={status}>
            <h4>{label}</h4>
            {tasks.filter((task) => task.status === status).map((task) => (
              <article key={task.taskId} className="app-kanban-card">
                <strong>{task.title}</strong>
                <span>{task.assignee || "Unassigned"}</span>
                {task.status === "blocked" ? <p>Blocked. No completed result is stored for this task.</p> : task.detail ? <p>{task.detail}</p> : null}
                <div className="app-card-actions">
                  {TASK_COLUMNS.filter(([next]) => next !== status).map(([next, nextLabel]) => (
                    <button key={next} type="button" className="app-card-action" onClick={() => move(task.taskId, next)}>{nextLabel}</button>
                  ))}
                </div>
              </article>
            ))}
          </section>
        ))}
      </div>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        if (!title.trim()) return;
        onError(null);
        void createAgentTask({ title: title.trim(), detail: `Company ${company.name}` }, apiKey)
          .then(() => { setTitle(""); onError("Task created in the workspace. It appears on this board after the next company refresh if it is linked to a company delegation. Manual tasks stay in the workspace task list."); })
          .catch((err) => onError(paneError(err)));
      }}>
        <label>New workspace task<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <button type="submit" className="app-card-action">Create task</button>
      </form>
      <p className="app-muted">Retry of a failed CEO run is available from the company chat error action when a previous request exists. The task API has no separate retry endpoint.</p>
    </div>
  );
}

function CompanyWorkflows({ apiKey, onError }: { apiKey: string; onError: (value: string | null) => void }) {
  const t = useT();
  const [rows, setRows] = useState<WorkflowRecord[]>([]);
  const [name, setName] = useState("");
  const [steps, setSteps] = useState("");
  const [busy, setBusy] = useState("");
  const reload = () => listWorkflows(apiKey).then(setRows);
  useEffect(() => {
    reload().catch((err) => onError(paneError(err)));
  }, [apiKey, onError]);
  const create = async (event: FormEvent) => {
    event.preventDefault();
    const parsed = steps.split("\n").map((line) => line.trim()).filter(Boolean).map((prompt) => ({ title: prompt.slice(0, 80), prompt }));
    if (!name.trim() || parsed.length === 0) return;
    setBusy("create");
    onError(null);
    try {
      await createWorkflow({ name: name.trim(), steps: parsed }, apiKey);
      setName("");
      setSteps("");
      await reload();
    } catch (err) {
      onError(paneError(err));
    } finally {
      setBusy("");
    }
  };
  return (
    <div className="app-company-body">
      <p className="app-kicker">{t("company.professional")}</p>
      <h3>{t("company.routines")}</h3>
      <p className="app-muted">{t("company.routinesLead")}</p>
      {rows.length === 0 && <p className="app-muted">{t("company.routinesEmpty")}</p>}
      <ul className="app-plain-list">
        {rows.map((workflow) => {
          const last = workflow.runs?.[workflow.runs.length - 1];
          return (
            <li key={workflow.workflowId}>
              <strong>{workflow.name}</strong>
              <span>{workflow.status || "saved"} · {last?.status || "—"}</span>
              <button type="button" className="app-card-action" disabled={busy === workflow.workflowId} onClick={() => {
                setBusy(workflow.workflowId);
                void runWorkflow(workflow.workflowId, apiKey)
                  .then(() => reload())
                  .catch((err) => onError(paneError(err)))
                  .finally(() => setBusy(""));
              }}>{busy === workflow.workflowId ? t("company.running") : t("company.run")}</button>
            </li>
          );
        })}
      </ul>
      <h3>{t("company.createRoutine")}</h3>
      <form className="app-form" onSubmit={(event) => void create(event)}>
        <label>{t("company.routineName")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>{t("company.routineSteps")}<textarea value={steps} onChange={(event) => setSteps(event.target.value)} rows={4} required placeholder={t("company.routineStepsHint")} /></label>
        <button type="submit" className="app-card-action" disabled={busy === "create"}>{t("company.saveRoutine")}</button>
      </form>
    </div>
  );
}

function CompanyConnections({ apiKey, company, onError }: { apiKey: string; company: CompanySnapshot; onError: (value: string | null) => void }) {
  const t = useT();
  const [connectors, setConnectors] = useState<ConnectConnector[]>([]);
  useEffect(() => {
    fetchConnectCatalog(apiKey).then((catalog) => setConnectors(catalog.connectors || [])).catch((err: unknown) => onError(paneError(err)));
  }, [apiKey, onError]);
  const connected = connectors.filter((connector) => connector.status === "connected" || connector.account?.status === "connected");
  return (
    <div className="app-company-body">
      <CompanySocialConnect onError={onError} />
      {company.business?.note && <p className="app-muted">{company.business.note}</p>}
      <h3>{t("company.appsTitle")}</h3>
      <p className="app-muted">{t("company.appsLead")}</p>
      <p className="app-muted">{connected.length}/{connectors.length} {t("company.socialConnected")}</p>
      <Link className="app-card-action app-card-action-primary" to="/connections">{t("company.openConnections")}</Link>
    </div>
  );
}

function CompanyKnowledge({ apiKey, company, onError }: { apiKey: string; company: CompanySnapshot; onError: (value: string | null) => void }) {
  const t = useT();
  const [docs, setDocs] = useState<Array<{ docId: string; title: string; snippet?: string }>>([]);
  const [query, setQuery] = useState("");
  const reload = (q?: string) => listKnowledgeDocs(apiKey, q).then(setDocs).catch((err) => onError(paneError(err)));
  useEffect(() => { void reload(); }, [apiKey]);
  return (
    <div className="app-company-body">
      <h3>{t("company.knowledge")}</h3>
      <p className="app-muted">Knowledge search uses the workspace document store. Company-only document permissions are not configured, so this list is the workspace library plus documents saved from this company&apos;s finished work.</p>
      <form className="app-form" onSubmit={(event) => { event.preventDefault(); void reload(query); }}>
        <label>Search<input value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <button type="submit" className="app-card-action">Search</button>
      </form>
      <h4>Saved from this company</h4>
      {(company.documents || []).length === 0 && <p className="app-muted">No company documents saved yet.</p>}
      <ul className="app-plain-list">
        {(company.documents || []).map((doc) => <li key={doc.docId || doc.title}><strong>{doc.title}</strong><span>{doc.updatedAt || "Saved"}</span></li>)}
      </ul>
      <h4>Workspace documents</h4>
      {docs.length === 0 && <p className="app-muted">No workspace documents matched.</p>}
      <ul className="app-plain-list">
        {docs.map((doc) => <li key={doc.docId}><strong>{doc.title}</strong><span>{doc.snippet || "No preview"}</span></li>)}
      </ul>
      <Link to="/knowledge">Open Knowledge</Link>
    </div>
  );
}

function kpiMeasure(kpi: NonNullable<CompanySnapshot["kpis"]>[number], t: (key: "company.kpiDone" | "company.kpiCited" | "company.kpiTasks" | "company.kpiObjectives" | "company.kpiOpen") => string): string {
  if (kpi.measuredValue == null && kpi.measuredDone == null) return t("company.kpiOpen");
  const done = kpi.measuredDone ?? 0;
  const total = kpi.measuredTotal ?? 0;
  const parts = [`${done} ${t("company.kpiDone")}`, `${total} ${t("company.kpiTasks")}`];
  if (kpi.measuredCited != null) parts.unshift(`${kpi.measuredCited} ${t("company.kpiCited")}`);
  if (kpi.kpiId === "research-briefs" && kpi.measuredObjectives != null) parts.push(`${kpi.measuredObjectives} ${t("company.kpiObjectives")}`);
  if (kpi.kpiId === "open-work") return `${kpi.measuredValue ?? 0} ${t("company.kpiOpen")}`;
  return parts.join(" · ");
}

function Performance({ company }: { company: CompanySnapshot }) {
  const t = useT();
  const tasks = company.tasks || [];
  const done = tasks.filter((task) => task.status === "done").length;
  const blocked = tasks.filter((task) => task.status === "blocked").length;
  const rate = tasks.length ? `${Math.round((done / tasks.length) * 100)}%` : "0%";
  const sales = company.sales;
  const revenue = sales?.available
    ? `${sales.revenue ?? 0}${sales.currency ? ` ${sales.currency}` : ""}`
    : t("company.noShopSales");
  return (
    <div className="app-company-body">
      <h3>{t("company.performance")}</h3>
      <p className="app-muted">{t("company.performanceLead")}</p>
      <div className="app-dash-kpis">
        <div className="app-dash-kpi"><span>{t("company.kpiCompanyTasks")}</span><strong>{tasks.length}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiDone")}</span><strong>{done}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiBlocked")}</span><strong>{blocked}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiCompletion")}</span><strong>{rate}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiDelegations")}</span><strong>{(company.delegations || []).length}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiOrders")}</span><strong>{sales?.available ? sales.orders : t("company.noShopSales")}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.kpiRevenue")}</span><strong>{revenue}</strong></div>
      </div>
      <h4>{t("company.departmentLoad")}</h4>
      <ul className="app-plain-list">
        {(company.departments || []).map((department) => {
          const rows = tasks.filter((task) => task.title.startsWith(`${department.name}:`));
          return <li key={department.departmentId}><strong>{department.name}</strong><span>{rows.length} {t("company.kpiTasks")} · {rows.filter((task) => task.status === "done").length} {t("company.kpiDone")} · {rows.filter((task) => task.status === "blocked").length} {t("company.kpiBlocked")}</span></li>;
        })}
      </ul>
      {(company.kpis || []).length > 0 && (
        <>
          <h4>{t("company.kpiTargets")}</h4>
          <ul className="app-plain-list">
            {(company.kpis || []).map((kpi) => <li key={kpi.kpiId || kpi.name}><strong>{kpi.name}</strong><span>{kpi.target || t("company.kpiNoTarget")} · {kpiMeasure(kpi, t)}</span></li>)}
          </ul>
        </>
      )}
    </div>
  );
}

function Budget({ apiKey, company, onError }: { apiKey: string; company: CompanySnapshot; onError: (value: string | null) => void }) {
  const t = useT();
  const [costs, setCosts] = useState<{ count: number; estimatedUsd: number; actualUsd: number | null; actualAvailable: boolean; promptTokens: number; completionTokens: number } | null>(null);
  useEffect(() => {
    fetchCosts(apiKey).then(setCosts).catch((err) => onError(paneError(err)));
  }, [apiKey, onError]);
  return (
    <div className="app-company-body">
      <h3>{t("company.budgetUsage")}</h3>
      <p className="app-muted">Usage is the workspace cost ledger. A separate company budget cap is not configured, so agents are not stopped by a company spending limit.</p>
      <div className="app-dash-kpis">
        <div className="app-dash-kpi"><span>Estimated cost</span><strong>{costs ? `$${costs.estimatedUsd.toFixed(2)}` : "Loading"}</strong></div>
        <div className="app-dash-kpi"><span>Actual cost</span><strong>{costs?.actualAvailable && costs.actualUsd != null ? `$${costs.actualUsd.toFixed(2)}` : "Not available"}</strong></div>
        <div className="app-dash-kpi"><span>Billed runs</span><strong>{costs?.count ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>Prompt tokens</span><strong>{costs?.promptTokens ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>Completion tokens</span><strong>{costs?.completionTokens ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>Company budget cap</span><strong>Not configured</strong></div>
      </div>
      <h4>{t("company.customize")}</h4>
      <p><a href={`/companies/${company.companyId}/customize`}>{t("company.openCustomize")}</a></p>
      <h4>{t("company.approvalNotes")}</h4>
      <p className="app-muted">{t("company.approvalNotesHelp")}</p>
      {(company.approvalPolicies || []).length === 0 && <p className="app-muted">{t("company.approvalNotesEmpty")}</p>}
      <ul className="app-plain-list">
        {(company.approvalPolicies || []).map((policy) => <li key={policy}>{policy}</li>)}
      </ul>
    </div>
  );
}

function CompanySettings({
  apiKey,
  company,
  onCompany,
  onError,
}: {
  apiKey: string;
  company: CompanySnapshot;
  onCompany: (company: CompanySnapshot) => void;
  onError: (value: string | null) => void;
}) {
  const t = useT();
  const [name, setName] = useState(company.name);
  const [about, setAbout] = useState(company.about || "");
  const [industry, setIndustry] = useState(company.industry || "");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setName(company.name);
    setAbout(company.about || "");
    setIndustry(company.industry || "");
  }, [company]);
  return (
    <div className="app-company-body">
      <h3>{t("company.companySettings")}</h3>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        setBusy(true);
        onError(null);
        void updateCompany(company.companyId, { name: name.trim(), about: about.trim(), industry: industry.trim() }, apiKey)
          .then(onCompany)
          .catch((err) => onError(paneError(err)))
          .finally(() => setBusy(false));
      }}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>Description<textarea value={about} onChange={(event) => setAbout(event.target.value)} rows={3} /></label>
        <label>Business type<input value={industry} onChange={(event) => setIndustry(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Save settings</button>
      </form>
      <p className="app-muted">Avatar, default language, timezone, and company membership are not stored on the company record. Workspace members stay in Settings.</p>
      <Link to="/settings">Open workspace settings</Link>
    </div>
  );
}

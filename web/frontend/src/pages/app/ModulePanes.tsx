import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  createAgentSkill,
  createWorkflow,
  deleteAgentSkill,
  deleteKnowledgeDoc,
  deployCompany,
  importAgentSkillMarkdown,
  importAgentSkillZip,
  fetchAccountMe,
  fetchAgentSkillMarkdown,
  fetchBillingStatus,
  ingestKnowledgeDoc,
  installAgentTemplate,
  listAgentTemplates,
  listKnowledgeDocs,
  listWorkflows,
  runWorkflow,
  uploadKnowledgeFile,
  type AccountMe,
  type AgentTemplate,
  type BillingStatus,
  type CompanySnapshot,
  type CompanyTemplate,
  type WorkflowRecord,
} from "../../api";
import { useT } from "../../i18n";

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

function fileBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const comma = result.indexOf(",");
      resolve(comma >= 0 ? result.slice(comma + 1) : result);
    };
    reader.onerror = () => reject(new Error("The file could not be read."));
    reader.readAsDataURL(file);
  });
}

export function AgentsPane({
  apiKey,
  skills,
  onChanged,
}: {
  apiKey: string;
  skills: Array<{ skillId: string; name: string; tags?: string[]; description?: string; whenToUse?: string }>;
  onChanged: () => void;
}) {
  const t = useT();
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [name, setName] = useState("");
  const [whenToUse, setWhenToUse] = useState("");
  const [instructions, setInstructions] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    listAgentTemplates().then(setTemplates).catch((err) => setError(paneError(err)));
  }, []);

  const create = async (event: FormEvent) => {
    event.preventDefault();
    if (!name.trim() || !instructions.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await createAgentSkill({ name: name.trim(), body: instructions.trim(), description: whenToUse.trim(), whenToUse: whenToUse.trim() }, apiKey);
      setName("");
      setWhenToUse("");
      setInstructions("");
      onChanged();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-panel"><div className="app-panel-inner">
      <h2>{t("agents.mine")}</h2>
      {skills.length === 0 && <p className="app-muted">{t("agents.empty")}</p>}
      {([
        ["Company", (skill: { tags?: string[] }) => (skill.tags || []).includes("company") || (skill.tags || []).includes("agent-template")],
        ["Social business", (skill: { tags?: string[] }) => (skill.tags || []).includes("social-business")],
        ["Connections", (skill: { tags?: string[] }) => (skill.tags || []).includes("connection")],
        ["Operating practices", (skill: { tags?: string[] }) => (skill.tags || []).includes("practice")],
        ["Added skills", (skill: { tags?: string[] }) => !(skill.tags || []).some((tag) => ["company", "agent-template", "social-business", "connection", "practice"].includes(tag))],
      ] as const).map(([title, match]) => {
        const rows = skills.filter(match);
        if (rows.length === 0) return null;
        return (
          <section key={title}>
            <h3>{title}</h3>
            <ul className="app-cards">
              {rows.map((skill) => (
                <li key={skill.skillId}>
                  <Link to={`/app/agents/${skill.skillId}`} className="app-agent-row">
                    <strong>{skill.name}</strong>
                    <span className="app-badge">{skill.whenToUse || skill.description || "Workspace agent"}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        );
      })}

      <h2>{t("agents.create")}</h2>
      <form className="app-form" onSubmit={(event) => void create(event)}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>When to use<input value={whenToUse} onChange={(event) => setWhenToUse(event.target.value)} placeholder="Use when the task matches this skill" /></label>
        <label>Instructions<textarea value={instructions} onChange={(event) => setInstructions(event.target.value)} rows={5} required /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Save agent</button>
      </form>

      <h2>{t("agents.addSkill")}</h2>
      <p className="app-muted">Upload a SKILL.md file or a zip from Claude, Codex, NVIDIA, or Adobe. Chat sees the name and when to use it, and loads the instructions only when the task matches. A skill that needs a missing app connection stops and names that connection.</p>
      <label className="app-card-action">
        Upload skill file
        <input type="file" accept=".md,.zip,text/markdown,application/zip" hidden onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          setBusy(true);
          setError(null);
          const done = file.name.toLowerCase().endsWith(".zip")
            ? fileBase64(file).then((content) => importAgentSkillZip(content, apiKey))
            : file.text().then((markdown) => importAgentSkillMarkdown(markdown, apiKey));
          void done.then(() => onChanged()).catch((err) => setError(paneError(err))).finally(() => setBusy(false));
        }} />
      </label>

      <h2>{t("agents.templates")}</h2>
      <p className="app-muted">Role templates install automatically when you open this workspace. Re-install only if one was removed.</p>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      <ul className="app-cards">
        {templates.map((template) => {
          const installed = skills.some(
            (skill) =>
              skill.name === template.name ||
              (skill.tags || []).includes(`template:${template.templateId}`),
          );
          return (
            <li key={template.templateId}>
              <strong>{template.name}</strong>
              <span>{template.summary}</span>
              {installed ? (
                <span className="app-badge">Ready</span>
              ) : (
                <button type="button" className="app-card-action" disabled={busy} onClick={() => {
                  setBusy(true);
                  setError(null);
                  void installAgentTemplate(template.templateId, apiKey)
                    .then(() => onChanged())
                    .catch((err) => setError(paneError(err)))
                    .finally(() => setBusy(false));
                }}>Install</button>
              )}
            </li>
          );
        })}
      </ul>
    </div></div>
  );
}

export function AgentProfile({
  apiKey,
  skillId,
  name,
  onDeleted,
}: {
  apiKey: string;
  skillId: string;
  name: string;
  onDeleted: () => void;
}) {
  const [markdown, setMarkdown] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchAgentSkillMarkdown(skillId, apiKey)
      .then((text) => setMarkdown(text.replace(/^---[\s\S]*?---\s*/, "").trim()))
      .catch((err) => setError(paneError(err)));
  }, [apiKey, skillId]);

  return (
    <div className="app-module-strip">
      <div className="app-panel-inner">
        <h2>{name}</h2>
        <p className="app-muted">Tasks sent below run through the shared Ask runtime with this agent.</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        {markdown && <pre className="app-skill-body">{markdown}</pre>}
        <button type="button" className="app-card-action" onClick={() => {
          void deleteAgentSkill(skillId, apiKey).then(onDeleted).catch((err) => setError(paneError(err)));
        }}>Delete agent</button>
      </div>
    </div>
  );
}

const RUNNING_STATUSES = new Set(["running", "queued", "active", "started"]);
const DONE_STATUSES = new Set(["done", "completed", "cancelled"]);

function companyAgents(company: CompanySnapshot): Array<{ skillId: string; name: string; role: string }> {
  const rows: Array<{ skillId: string; name: string; role: string }> = [];
  const seen = new Set<string>();
  const add = (skillId: string | undefined, name: string, role: string) => {
    const id = String(skillId || "").trim();
    if (!id || seen.has(id)) return;
    seen.add(id);
    rows.push({ skillId: id, name, role });
  };
  add(company.ceo?.skillId, company.ceo?.name || "AI CEO", "AI CEO");
  for (const department of company.departments || []) {
    const named = department.agents || [];
    if (named.length > 0) {
      for (const agent of named) add(agent.skillId, agent.name || agent.skillId, department.name);
    } else {
      for (const skillId of department.agentIds || []) add(skillId, skillId, department.name);
    }
  }
  return rows;
}

function companyIsWorking(company: CompanySnapshot): boolean {
  if ((company.openTaskCount || 0) > 0) return true;
  if ((company.tasks || []).some((task) => task.status === "open" || task.status === "active")) return true;
  if ((company.workforceRuns || []).some((run) => RUNNING_STATUSES.has(String(run.status || "")))) return true;
  return (company.delegations || []).some((row) => RUNNING_STATUSES.has(String(row.status || "")));
}

function modelLabel(company: CompanySnapshot, templates: CompanyTemplate[]): string {
  if (company.custom || company.templateId === "custom") return "Custom company";
  const template = templates.find((row) => row.templateId === company.templateId);
  return template?.name || company.templateId || "Company model";
}

export function CompaniesPane({
  apiKey,
  companies,
  templates,
  onOpen,
  onCreated,
  onRefresh,
}: {
  apiKey: string;
  companies: CompanySnapshot[];
  templates: CompanyTemplate[];
  onOpen: (id: string) => void;
  onCreated: (company: CompanySnapshot) => void;
  onRefresh?: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [departments, setDepartments] = useState("Marketing, Sales, Operations");
  const [busy, setBusy] = useState(false);
  const [updatedAt, setUpdatedAt] = useState(() => new Date());

  useEffect(() => {
    if (!onRefresh) return;
    onRefresh();
    setUpdatedAt(new Date());
    const timer = window.setInterval(() => {
      onRefresh();
      setUpdatedAt(new Date());
    }, 8000);
    return () => window.clearInterval(timer);
  }, [onRefresh]);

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

  const agentIds = new Set(companies.flatMap((company) => companyAgents(company).map((agent) => agent.skillId)));
  const workingCompanies = companies.filter(companyIsWorking);
  const workingAgentIds = new Set(workingCompanies.flatMap((company) => companyAgents(company).map((agent) => agent.skillId)));
  const departmentCount = companies.reduce((sum, company) => sum + (company.departments || []).length, 0);
  const openTasks = companies.reduce((sum, company) => sum + (company.openTaskCount ?? (company.tasks || []).filter((task) => task.status !== "done").length), 0);
  const openObjectives = companies.reduce(
    (sum, company) => sum + (company.objectives || []).filter((row) => !DONE_STATUSES.has(String(row.status || "open"))).length,
    0,
  );
  const runningRuns = companies.reduce(
    (sum, company) => sum + (company.workforceRuns || []).filter((run) => RUNNING_STATUSES.has(String(run.status || ""))).length,
    0,
  );
  const pendingApprovals = companies[0]?.pendingApprovalCount ?? companies[0]?.pendingApprovals?.length ?? 0;
  const estimatedUsd = companies[0]?.costs?.estimatedUsd;
  const grouped = new Map<string, CompanySnapshot[]>();
  for (const company of companies) {
    const key = modelLabel(company, templates);
    grouped.set(key, [...(grouped.get(key) || []), company]);
  }

  return (
    <div className="app-panel"><div className="app-panel-inner app-panel-wide">
      <div className="app-dash-head">
        <div>
          <h2>Company operations</h2>
          <p className="app-muted">Each company runs the AI CEO → department agents model. Counts come from live company snapshots.</p>
        </div>
        <p className="app-muted">Updated {updatedAt.toLocaleTimeString()}</p>
      </div>

      <div className="app-dash-kpis" aria-label="Company activity">
        <div className="app-dash-kpi"><span>Companies</span><strong>{companies.length}</strong></div>
        <div className="app-dash-kpi"><span>Agents assigned</span><strong>{agentIds.size}</strong></div>
        <div className="app-dash-kpi"><span>Agents on open work</span><strong>{workingAgentIds.size}</strong></div>
        <div className="app-dash-kpi"><span>Departments</span><strong>{departmentCount}</strong></div>
        <div className="app-dash-kpi"><span>Open tasks</span><strong>{openTasks}</strong></div>
        <div className="app-dash-kpi"><span>Open objectives</span><strong>{openObjectives}</strong></div>
        <div className="app-dash-kpi"><span>Running workflows</span><strong>{runningRuns}</strong></div>
        <div className="app-dash-kpi"><span>Pending approvals</span><strong>{pendingApprovals}</strong></div>
        <div className="app-dash-kpi"><span>Estimated cost</span><strong>{typeof estimatedUsd === "number" ? `$${estimatedUsd.toFixed(2)}` : "—"}</strong></div>
        <div className="app-dash-kpi"><span>Ask runs billed</span><strong>{companies[0]?.costs?.count ?? 0}</strong></div>
      </div>

      {companies.length === 0 && <p className="app-muted">The default AI Growth Company appears here after sign-in.</p>}

      {[...grouped.entries()].map(([model, rows]) => (
        <section key={model} className="app-dash-model">
          <h3>{model}</h3>
          <ul className="app-dash-companies">
            {rows.map((company) => {
              const agents = companyAgents(company);
              const working = companyIsWorking(company);
              const latest = company.delegations?.[0];
              return (
                <li key={company.companyId}>
                  <button type="button" className="app-dash-company" onClick={() => onOpen(company.companyId)}>
                    <div className="app-dash-company-top">
                      <strong>{company.name}</strong>
                      <span className={`app-dash-pill ${working ? "is-live" : ""}`}>{working ? "Working" : company.status || "Ready"}</span>
                    </div>
                    <p className="app-muted">
                      {company.ceo?.name || "AI CEO"}
                      {company.default ? " · Default company" : ""}
                      {company.industry ? ` · ${company.industry}` : ""}
                    </p>
                    <dl className="app-dash-metrics">
                      <div><dt>Agents</dt><dd>{agents.length}</dd></div>
                      <div><dt>Departments</dt><dd>{(company.departments || []).length}</dd></div>
                      <div><dt>Open tasks</dt><dd>{company.openTaskCount ?? 0}</dd></div>
                      <div><dt>Objectives</dt><dd>{(company.objectives || []).length}</dd></div>
                    </dl>
                    <ul className="app-dash-org">
                      {(company.departments || []).map((department) => {
                        const people = (department.agents || []).map((agent) => agent.name).filter(Boolean);
                        return (
                          <li key={department.departmentId}>
                            <strong>{department.name}</strong>
                            <span>{people.join(", ") || `${(department.agentIds || []).length} agents`}</span>
                          </li>
                        );
                      })}
                    </ul>
                    {(company.kpis || []).length > 0 && (
                      <p className="app-muted">KPIs: {(company.kpis || []).map((kpi) => kpi.target ? `${kpi.name} (${kpi.target})` : kpi.name).join(" · ")}</p>
                    )}
                    <p className="app-muted">
                      {latest ? `Latest work: ${latest.status || "delegated"}` : "No delegated work yet"}
                      {company.business?.facebookConnected ? " · Facebook connected" : " · Facebook not connected"}
                    </p>
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}

      <h2>Create a company</h2>
      <form className="app-form" onSubmit={(event) => void createCustom(event)}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>Mission<textarea value={about} onChange={(event) => setAbout(event.target.value)} rows={3} /></label>
        <label>Departments<input value={departments} onChange={(event) => setDepartments(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Create company</button>
      </form>

      <h2>Company models</h2>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      <ul className="app-cards">
        {templates.map((template) => (
          <li key={template.templateId}>
            <strong>{template.name}</strong>
            <span>{template.summary}</span>
            <span className="app-muted">{(template.departments || []).map((department) => department.name).join(" · ")}</span>
            <button type="button" className="app-card-action" disabled={!template.deployable || busy} onClick={() => {
              setBusy(true);
              setError(null);
              void deployCompany({ templateId: template.templateId, name: template.name }, apiKey)
                .then(onCreated)
                .catch((err) => setError(paneError(err)))
                .finally(() => setBusy(false));
            }}>{template.deployable ? "Create from this model" : template.blockedReason || "Unavailable"}</button>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

export function CompanyOverview({
  company,
  onObjective,
}: {
  company: CompanySnapshot;
  onObjective: (title: string) => Promise<void>;
}) {
  const [title, setTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="app-module-strip">
      <div className="app-panel-inner">
        <h2>{company.name}</h2>
        {company.about && <p>{company.about}</p>}
        <p className="app-muted">
          {company.ceo?.name ? `AI CEO: ${company.ceo.name}. ` : ""}
          Social business is this company's operating layer. Connect a channel to activate inbox, catalog, and publishing.
        </p>
        <p>
          <a href="/social-business">Open Social business</a>
          {company.business?.facebookConnected
            ? " · A Facebook Page is connected. Publishing still needs approval and a provider result."
            : " · Facebook is not connected, so public posts stay blocked."}
        </p>
        {company.business?.note && <p className="app-muted">{company.business.note}</p>}
        {company.delegations?.[0] && (
          <p className="app-muted">Latest company work: {company.delegations[0].status || "delegated"}.</p>
        )}
        {(company.documents || []).length > 0 && (
          <>
            <h3>Company documents</h3>
            <ul className="app-plain-list">
              {(company.documents || []).map((doc) => (
                <li key={doc.docId || doc.title}>
                  <strong>{doc.title}</strong>
                  <span>Saved from finished company work. Chat can find it later.</span>
                </li>
              ))}
            </ul>
          </>
        )}
        <h3>Departments</h3>
        {company.departments.length === 0 && <p className="app-muted">No departments yet.</p>}
        <ul className="app-plain-list">
          {company.departments.map((department) => {
            const people = (department.agents || []).map((agent) => agent.name);
            if (department.headSkillId && people.length === 0) people.push("Department lead assigned");
            return (
              <li key={department.departmentId}>
                <strong>{department.name}</strong>
                <span>{people.join(", ") || "No agents assigned"}</span>
              </li>
            );
          })}
        </ul>
        <h3>Objectives</h3>
        {(company.objectives || []).length === 0 && <p className="app-muted">No objectives yet.</p>}
        <ul className="app-plain-list">
          {(company.objectives || []).map((objective) => (
            <li key={objective.objectiveId}><strong>{objective.title}</strong><span>{objective.status || "open"}</span></li>
          ))}
        </ul>
        <form className="app-form" onSubmit={(event) => {
          event.preventDefault();
          const next = title.trim();
          if (!next) return;
          setError(null);
          void onObjective(next).then(() => setTitle("")).catch((err) => setError(paneError(err)));
        }}>
          <label>New objective<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
          <button type="submit" className="app-card-action">Add objective</button>
        </form>
        {(company.tasks || []).length > 0 && (
          <>
            <h3>Tasks</h3>
            <ul className="app-plain-list">
              {(company.tasks || []).slice(0, 8).map((task) => (
                <li key={task.taskId}><strong>{task.title}</strong><span>{task.status}</span></li>
              ))}
            </ul>
          </>
        )}
        {error && <p className="app-error-inline" role="alert">{error}</p>}
      </div>
    </div>
  );
}

export function WorkflowsPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [rows, setRows] = useState<WorkflowRecord[]>([]);
  const [name, setName] = useState("");
  const [steps, setSteps] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState<WorkflowRecord | null>(null);

  const reload = () => listWorkflows(apiKey).then(setRows);

  useEffect(() => {
    reload().catch((err) => setError(paneError(err)));
  }, [apiKey]);

  const create = async (event: FormEvent) => {
    event.preventDefault();
    const parsed = steps.split("\n").map((line) => line.trim()).filter(Boolean).map((prompt) => ({ title: prompt.slice(0, 80), prompt }));
    if (!name.trim() || parsed.length === 0) return;
    setBusy("create");
    setError(null);
    try {
      await createWorkflow({ name: name.trim(), steps: parsed }, apiKey);
      setName("");
      setSteps("");
      await reload();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  return (
    <div className="app-panel"><div className="app-panel-inner">
      <p className="app-kicker">{t("company.professional")}</p>
      <h2>{t("company.createRoutine")}</h2>
      <p className="app-muted">Each line is one step. Running the workflow executes those steps on the server through the shared Ask runtime.</p>
      <form className="app-form" onSubmit={(event) => void create(event)}>
        <label>{t("company.routineName")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>{t("company.routineSteps")}<textarea value={steps} onChange={(event) => setSteps(event.target.value)} rows={4} required placeholder={t("company.routineStepsHint")} /></label>
        <button type="submit" className="app-card-action" disabled={busy === "create"}>{t("company.saveRoutine")}</button>
      </form>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {rows.length === 0 && !error && (
        <div className="app-empty-panel">
          <h2>{t("company.routinesEmpty")}</h2>
          <p className="app-muted">{t("company.routinesLead")}</p>
        </div>
      )}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.workflowId}>
            <strong>{row.name}</strong>
            <span>{row.status || "saved"} · {(row.nodes || []).length} steps</span>
            <button type="button" className="app-card-action" disabled={busy === row.workflowId} onClick={() => {
              setBusy(row.workflowId);
              setError(null);
              void runWorkflow(row.workflowId, apiKey)
                .then((workflow) => {
                  setResult(workflow);
                  return reload();
                })
                .catch((err) => setError(paneError(err)))
                .finally(() => setBusy(""));
            }}>{busy === row.workflowId ? t("company.running") : t("company.run")}</button>
          </li>
        ))}
      </ul>
      {result && (
        <div className="app-empty-panel">
          <h2>{result.name} · {result.status || "done"}</h2>
          <ul className="app-plain-list">
            {(result.runs?.[result.runs.length - 1]?.outputs || []).map((output, index) => (
              <li key={`${result.workflowId}-${index}`}>
                <strong>{output.title || output.type || "Step"}</strong>
                <span>{output.error || output.answer || ""}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div></div>
  );
}

export function KnowledgePane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [rows, setRows] = useState<Array<{ docId: string; title: string; snippet?: string }>>([]);
  const [query, setQuery] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const reload = (q?: string) => listKnowledgeDocs(apiKey, q).then(setRows);

  useEffect(() => {
    reload().catch((err) => setError(paneError(err)));
  }, [apiKey]);

  const saveText = async (event: FormEvent) => {
    event.preventDefault();
    if (!title.trim() || !text.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await ingestKnowledgeDoc({ title: title.trim(), text: text.trim(), visibility: "tenant" }, apiKey);
      setTitle("");
      setText("");
      await reload(query.trim() || undefined);
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-panel"><div className="app-panel-inner">
      <h2>{t("knowledge.add")}</h2>
      <p className="app-muted">Documents stay in this workspace. Chat can retrieve them later, including long results saved from finished company work. Memory in the context panel is separate from these files.</p>
      <form className="app-form" onSubmit={(event) => void saveText(event)}>
        <label>Title<input value={title} onChange={(event) => setTitle(event.target.value)} required /></label>
        <label>Text<textarea value={text} onChange={(event) => setText(event.target.value)} rows={4} required /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Save document</button>
      </form>
      <label className="app-file-pick">
        Upload PDF, DOCX, XLSX, CSV, TXT, Markdown, or HTML
        <input type="file" accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.markdown,.html,.htm,.json" onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (!file) return;
          if (file.size > 2_000_000) {
            setError("Files larger than 2 MB are not accepted.");
            return;
          }
          setBusy(true);
          setError(null);
          void fileBase64(file)
            .then((contentBase64) => uploadKnowledgeFile({ filename: file.name, contentBase64, visibility: "tenant" }, apiKey))
            .then(() => reload(query.trim() || undefined))
            .catch((err) => setError(paneError(err)))
            .finally(() => setBusy(false));
        }} />
      </label>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        setError(null);
        void reload(query.trim() || undefined).catch((err) => setError(paneError(err)));
      }}>
        <label>Search<input value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <button type="submit" className="app-card-action">Search</button>
      </form>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {rows.length === 0 && !error && (
        <div className="app-empty-panel">
          <h2>{t("knowledge.empty")}</h2>
          <p className="app-muted">Saved documents and successful uploads appear here.</p>
        </div>
      )}
      {rows.length > 0 && <h2>{t("knowledge.documents")}</h2>}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.docId}>
            <strong>{row.title}</strong>
            <span>{row.snippet || ""}</span>
            <button type="button" className="app-card-action" onClick={() => {
              void deleteKnowledgeDoc(row.docId, apiKey)
                .then(() => reload(query.trim() || undefined))
                .catch((err) => setError(paneError(err)));
            }}>Delete</button>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

export function SettingsPane({
  apiKey,
  theme,
  onTheme,
}: {
  apiKey: string;
  theme: "light" | "dark";
  onTheme: (theme: "light" | "dark") => void;
}) {
  const [account, setAccount] = useState<AccountMe | null>(null);
  const [billing, setBilling] = useState<BillingStatus | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([fetchAccountMe(apiKey), fetchBillingStatus(apiKey)])
      .then(([me, status]) => {
        setAccount(me);
        setBilling(status);
      })
      .catch((err) => setError(paneError(err)));
  }, [apiKey]);

  return (
    <div className="app-panel"><div className="app-panel-inner">
      <div className="app-settings-card">
        <h2>Account</h2>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <p><strong>Name</strong> {account?.name || "Loading"}</p>
        <p><strong>Email</strong> {account?.email || "No email on this account"}</p>
        <p><strong>Plan</strong> {billing?.plan || account?.plan || "Loading"}</p>
        {billing && <p><strong>Usage</strong> {billing.eventsInPeriod} events{billing.eventsLimit != null ? ` of ${billing.eventsLimit}` : ""}</p>}
        <label className="app-setting">
          Theme
          <select value={theme} onChange={(event) => onTheme(event.target.value === "dark" ? "dark" : "light")}>
            <option value="light">Light — white background</option>
            <option value="dark">Dark — black background</option>
          </select>
        </label>
        <p><Link to="/settings/models">Model provider settings</Link></p>
        <p><Link to="/billing">Billing</Link></p>
        <p><Link to="/account">Account and data</Link></p>
        <p className="app-muted">Provider keys stay on the server or in the existing model settings. This page does not display secret values.</p>
      </div>
    </div></div>
  );
}

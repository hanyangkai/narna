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
      <h2>My agents</h2>
      {skills.length === 0 && <p className="app-muted">No agents are installed in this workspace.</p>}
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

      <h2>Create agent</h2>
      <form className="app-form" onSubmit={(event) => void create(event)}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>When to use<input value={whenToUse} onChange={(event) => setWhenToUse(event.target.value)} placeholder="Use when the task matches this skill" /></label>
        <label>Instructions<textarea value={instructions} onChange={(event) => setInstructions(event.target.value)} rows={5} required /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Save agent</button>
      </form>

      <h2>Add a skill</h2>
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

      <h2>Agent templates</h2>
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

export function CompaniesPane({
  apiKey,
  companies,
  templates,
  onOpen,
  onCreated,
}: {
  apiKey: string;
  companies: CompanySnapshot[];
  templates: CompanyTemplate[];
  onOpen: (id: string) => void;
  onCreated: (company: CompanySnapshot) => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [departments, setDepartments] = useState("Marketing, Sales, Operations");
  const [busy, setBusy] = useState(false);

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
    <div className="app-panel"><div className="app-panel-inner">
      <h2>My Companies</h2>
      {companies.length === 0 && <p className="app-muted">The default AI Growth Company appears here after sign-in.</p>}
      <ul className="app-cards">
        {companies.map((company) => (
          <li key={company.companyId}>
            <button type="button" className="app-card-open" onClick={() => onOpen(company.companyId)}>
              <strong>{company.name}</strong>
              <span>{company.industry ? company.industry.replace(/\b\w/g, (letter) => letter.toUpperCase()) : company.status || "Open company"}</span>
            </button>
          </li>
        ))}
      </ul>

      <h2>Create a company</h2>
      <form className="app-form" onSubmit={(event) => void createCustom(event)}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>Mission<textarea value={about} onChange={(event) => setAbout(event.target.value)} rows={3} /></label>
        <label>Departments<input value={departments} onChange={(event) => setDepartments(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>Create company</button>
      </form>

      <h2>Company templates</h2>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      <ul className="app-cards">
        {templates.map((template) => (
          <li key={template.templateId}>
            <strong>{template.name}</strong>
            <span>{template.summary}</span>
            <button type="button" className="app-card-action" disabled={!template.deployable || busy} onClick={() => {
              setBusy(true);
              setError(null);
              void deployCompany({ templateId: template.templateId, name: template.name }, apiKey)
                .then(onCreated)
                .catch((err) => setError(paneError(err)))
                .finally(() => setBusy(false));
            }}>{template.deployable ? "Create from template" : template.blockedReason || "Unavailable"}</button>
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
      <h2>Create workflow</h2>
      <p className="app-muted">Each line is one step. Running the workflow executes those steps on the server through the shared Ask runtime.</p>
      <form className="app-form" onSubmit={(event) => void create(event)}>
        <label>Name<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>Steps<textarea value={steps} onChange={(event) => setSteps(event.target.value)} rows={4} required placeholder="Summarize this week's open orders" /></label>
        <button type="submit" className="app-card-action" disabled={busy === "create"}>Save workflow</button>
      </form>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {rows.length === 0 && !error && (
        <div className="app-empty-panel">
          <h2>No workflows yet</h2>
          <p className="app-muted">Saved workflows appear here and can be run from this page.</p>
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
            }}>{busy === row.workflowId ? "Running" : "Run"}</button>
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
      <h2>Add knowledge</h2>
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
          <h2>No documents yet</h2>
          <p className="app-muted">Saved documents and successful uploads appear here.</p>
        </div>
      )}
      {rows.length > 0 && <h2>Documents</h2>}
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
            <option value="light">Light</option>
            <option value="dark">Dark</option>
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

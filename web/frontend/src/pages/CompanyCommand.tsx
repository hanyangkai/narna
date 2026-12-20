import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  createCompanyObjective,
  delegateCompanyObjective,
  fetchCompany,
  fetchWorkforce,
  listCompanies,
  updateCompany,
  type CompanySnapshot,
} from "../api";
import CompanyNav from "../components/CompanyNav";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function useActiveCompany() {
  const [params, setParams] = useSearchParams();
  const [companies, setCompanies] = useState<CompanySnapshot[]>([]);
  const [company, setCompany] = useState<CompanySnapshot | null>(null);
  const [error, setError] = useState<string | null>(null);
  const companyId = params.get("id") || "";

  const reload = async (id = companyId) => {
    const rows = await listCompanies(apiKey());
    setCompanies(rows);
    const wanted = id || rows[0]?.companyId || "";
    if (!wanted) {
      setCompany(null);
      return;
    }
    if (wanted !== companyId) setParams({ id: wanted });
    setCompany(await fetchCompany(wanted, apiKey()));
  };

  useEffect(() => {
    reload().catch((e) => setError(e instanceof Error ? e.message : String(e)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [companyId]);

  return { companies, company, error, setError, reload, companyId: company?.companyId || companyId };
}

function CompanyPicker({
  companies,
  companyId,
}: {
  companies: CompanySnapshot[];
  companyId: string;
}) {
  if (companies.length < 2) return null;
  return (
    <label className="company-picker">
      Active company
      <select
        value={companyId}
        onChange={(e) => {
          const next = e.target.value;
          const path = window.location.pathname;
          window.location.assign(`${path}?id=${encodeURIComponent(next)}`);
        }}
      >
        {companies.map((row) => (
          <option key={row.companyId} value={row.companyId}>
            {row.name}
          </option>
        ))}
      </select>
    </label>
  );
}

function departmentTasks(company: CompanySnapshot, departmentName: string) {
  return (company.tasks || []).filter((task) => task.title.startsWith(`${departmentName}:`));
}

export function CompanyCommandCenter() {
  const { companies, company, error, setError, reload } = useActiveCompany();
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");

  useEffect(() => {
    if (company) {
      setName(company.name);
      setAbout(company.about || "");
    }
  }, [company]);

  if (!company) {
    return (
      <div className="company-page">
        <CompanyNav />
        <header className="company-hero">
          <p className="company-kicker">Company Command Center</p>
          <h1>Operate a company from here</h1>
          <p>{error || "Deploy an AI company to open the command center."}</p>
        </header>
        <Link className="btn btn-primary" to="/companies">
          Explore companies
        </Link>
      </div>
    );
  }

  const agentCount = company.departments.reduce((sum, dept) => sum + (dept.agents?.length || dept.agentIds?.length || 0), 0);

  return (
    <div className="company-page company-page-wide">
      <CompanyNav />
      <CompanyPicker companies={companies} companyId={company.companyId} />
      <header className="company-hero">
        <p className="company-kicker">Company Command Center</p>
        <h1>{company.name}</h1>
        <p>{company.about || "No business context yet."}</p>
        <p className="company-muted">{company.disclaimer}</p>
        <div className="company-hero-actions">
          <Link className="btn btn-primary" to={`/company/ceo?id=${company.companyId}`}>
            Give AI CEO an objective
          </Link>
          <Link className="btn btn-secondary" to={`/company/org?id=${company.companyId}`}>
            View organization
          </Link>
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      <section className="company-metrics">
        <article>
          <strong>{company.departments.length}</strong>
          <span>Departments</span>
        </article>
        <article>
          <strong>{agentCount}</strong>
          <span>Assigned AI roles</span>
        </article>
        <article>
          <strong>{company.openTaskCount ?? company.tasks?.length ?? 0}</strong>
          <span>Open company tasks</span>
        </article>
        <article>
          <strong>{company.pendingApprovalCount ?? 0}</strong>
          <span>Pending approvals</span>
        </article>
        <article>
          <strong>{company.costs?.estimatedUsd ?? 0}</strong>
          <span>Workspace estimated model USD</span>
        </article>
      </section>
      <div className="company-split">
        <section className="company-panel">
          <h2>AI CEO</h2>
          <p>
            <strong>{company.ceo?.name || "AI CEO"}</strong>
          </p>
          <p className="company-muted">
            Coordinates objectives, creates department tasks, and starts a real workforce run. It cannot grant
            itself new permissions or skip approvals.
          </p>
          <Link to={`/company/ceo?id=${company.companyId}`}>Open AI CEO workspace</Link>
        </section>
        <section className="company-panel">
          <h2>Company context</h2>
          <label>
            Name
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Business context
            <textarea value={about} onChange={(e) => setAbout(e.target.value)} rows={3} />
          </label>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void updateCompany(company.companyId, { name, about }, apiKey())
                .then(() => reload())
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Save
          </button>
        </section>
      </div>
      <section className="company-panel">
        <h2>Department status</h2>
        <div className="company-org-depts">
          {company.departments.map((dept) => {
            const tasks = departmentTasks(company, dept.name);
            const open = tasks.filter((task) => task.status !== "done").length;
            return (
              <article key={dept.departmentId} className="company-org-dept">
                <strong>{dept.name}</strong>
                <p className="company-muted">
                  {(dept.agents || []).length} roles · {open} open tasks
                </p>
                <ul>
                  {(dept.agents || []).map((agent) => (
                    <li key={agent.skillId}>{agent.name}</li>
                  ))}
                </ul>
              </article>
            );
          })}
        </div>
      </section>
      <div className="company-split">
        <section className="company-panel">
          <h2>Objectives</h2>
          {(company.objectives || []).length === 0 && <p>No objectives yet. Assign one in the AI CEO workspace.</p>}
          <ul>
            {(company.objectives || []).map((item) => (
              <li key={item.objectiveId}>
                {item.title} · {item.status}
              </li>
            ))}
          </ul>
        </section>
        <section className="company-panel">
          <h2>KPI definitions</h2>
          {(company.kpis || []).length === 0 && <p className="company-muted">No KPI definitions on this company.</p>}
          <ul>
            {(company.kpis || []).map((kpi) => (
              <li key={kpi.kpiId || kpi.name}>
                {kpi.name}
                {kpi.target ? ` · ${kpi.target}` : ""}
              </li>
            ))}
          </ul>
          <p className="company-muted">These are targets, not measured results. The Command Center does not invent performance numbers.</p>
        </section>
      </div>
      <section className="company-panel">
        <h2>Running work</h2>
        {(company.tasks || []).length === 0 && <p>No delegated tasks yet.</p>}
        {(company.tasks || []).map((task) => (
          <article key={task.taskId} className="company-task">
            <strong>{task.title}</strong>
            <span>{task.status}</span>
          </article>
        ))}
        {(company.workforceRuns || []).map((run) => (
          <p key={run.runId}>
            Workforce {run.runId}: {run.status} · {run.objective}
          </p>
        ))}
      </section>
      <section className="company-panel">
        <h2>Pending approvals</h2>
        {(company.pendingApprovals || []).length === 0 && <p>No pending approvals in this workspace.</p>}
        <ul>
          {(company.pendingApprovals || []).map((item) => (
            <li key={item.approvalId}>
              {item.tool || "Restricted action"} · {item.status || "pending"}
            </li>
          ))}
        </ul>
        <Link to="/govern">Open approvals</Link>
      </section>
      <p className="company-footer-links">
        <Link to={`/company/org?id=${company.companyId}`}>Organization</Link>
        {" · "}
        <Link to={`/company/ceo?id=${company.companyId}`}>AI CEO</Link>
        {" · "}
        <Link to="/govern">Approvals</Link>
        {" · "}
        <Link to="/shop">Commerce / social</Link>
        {" · "}
        <Link to="/ask">Ask</Link>
      </p>
    </div>
  );
}

export function CompanyOrganization() {
  const { companies, company, error } = useActiveCompany();
  if (!company) {
    return (
      <div className="company-page">
        <CompanyNav />
        <p>{error || "No company deployed."}</p>
      </div>
    );
  }
  return (
    <div className="company-page company-page-wide">
      <CompanyNav />
      <CompanyPicker companies={companies} companyId={company.companyId} />
      <header className="company-hero">
        <p className="company-kicker">Organization</p>
        <h1>{company.name}</h1>
        <p>CEO, departments, and assigned AI roles. This chart uses the live company instance.</p>
      </header>
      <div className="company-org company-org-tree">
        <div className="company-org-ceo">
          <strong>{company.ceo?.name || "AI CEO"}</strong>
          <span>Sets objectives and reviews department work</span>
        </div>
        <div className="company-org-stem" aria-hidden="true" />
        <div className="company-org-depts">
          {company.departments.map((dept) => (
            <div key={dept.departmentId} className="company-org-dept">
              <strong>{dept.name}</strong>
              {(dept.responsibilities || []).length > 0 && (
                <p className="company-muted">{(dept.responsibilities || []).join(" · ")}</p>
              )}
              <ul>
                {(dept.agents || []).map((agent) => (
                  <li key={agent.skillId}>
                    {agent.name}
                    {agent.skillId === dept.headSkillId ? " · Head" : ""}
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

export function CompanyCeo() {
  const { companies, company, error, setError, reload } = useActiveCompany();
  const [title, setTitle] = useState("Build a 90-day growth plan for this brand");
  const [detail, setDetail] = useState("Research, draft, and report. Do not publish or spend.");
  const [busy, setBusy] = useState(false);
  const latestRun = useMemo(() => company?.workforceRuns?.[0], [company]);
  const latestObjective = company?.objectives?.[0];

  useEffect(() => {
    if (!latestRun || latestRun.status === "done" || latestRun.status === "error") return;
    const timer = window.setInterval(() => {
      void fetchWorkforce(latestRun.runId, apiKey())
        .then(() => reload())
        .catch(() => undefined);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [latestRun, reload]);

  if (!company) {
    return (
      <div className="company-page">
        <CompanyNav />
        <p>{error || "No company deployed."}</p>
      </div>
    );
  }

  const onDelegate = async () => {
    setBusy(true);
    setError(null);
    try {
      const objective = await createCompanyObjective(company.companyId, { title, detail }, apiKey());
      await delegateCompanyObjective(
        company.companyId,
        { objectiveId: objective.objectiveId, runWorkforce: true },
        apiKey()
      );
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="company-page company-page-wide">
      <CompanyNav />
      <CompanyPicker companies={companies} companyId={company.companyId} />
      <header className="company-hero">
        <p className="company-kicker">AI CEO workspace</p>
        <h1>Give the company an objective</h1>
        <p>
          The AI CEO creates department tasks and starts a real workforce run on the existing NARNA agent
          runtime. External actions still wait for approval.
        </p>
      </header>
      {error && <p className="error">{error}</p>}
      <div className="company-split">
        <section className="company-panel">
          <h2>Objective</h2>
          <label>
            Objective
            <input value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            Constraints
            <textarea value={detail} onChange={(e) => setDetail(e.target.value)} rows={3} />
          </label>
          <button type="button" className="btn btn-primary" disabled={busy || !title.trim()} onClick={() => void onDelegate()}>
            {busy ? "Delegating…" : "Ask AI CEO to plan and delegate"}
          </button>
        </section>
        <section className="company-panel">
          <h2>How the CEO works</h2>
          <ol>
            <li>Record the objective on this company.</li>
            <li>Create one task for each department, linked to that objective.</li>
            <li>Start a workforce run and wait for evidence.</li>
            <li>Hold public posts, customer messages, and spend for approval.</li>
          </ol>
          {latestObjective && (
            <p className="company-muted">
              Latest objective: {latestObjective.title} · {latestObjective.status}
            </p>
          )}
        </section>
      </div>
      <section className="company-panel">
        <h2>Delegated tasks</h2>
        {(company.tasks || []).length === 0 && <p>No department tasks yet.</p>}
        {(company.tasks || []).map((task) => (
          <article key={task.taskId} className="company-task">
            <strong>{task.title}</strong>
            <span>{task.status}</span>
            <p>{task.detail}</p>
          </article>
        ))}
      </section>
      <section className="company-panel">
        <h2>Workforce evidence</h2>
        {!latestRun && <p>No workforce run yet.</p>}
        {latestRun && (
          <>
            <p>
              {latestRun.runId} · {latestRun.status}
            </p>
            {(latestRun.outputs || []).length === 0 && <p className="company-muted">Waiting for the existing workforce runtime to return evidence.</p>}
            {(latestRun.outputs || []).map((item, idx) => (
              <article key={`${item.role}-${idx}`} className="company-task">
                <strong>{item.role}</strong>
                <p>{item.answer || "No output yet."}</p>
              </article>
            ))}
          </>
        )}
      </section>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  deployCompany,
  fetchCompanyTemplate,
  listCompanies,
  listCompanyTemplates,
  type CompanySnapshot,
  type CompanyTemplate,
} from "../api";
import CompanyNav from "../components/CompanyNav";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function PathCards() {
  return (
    <div className="company-paths">
      <article className="company-path">
        <p className="company-kicker">Hire AI Company</p>
        <h2>Use a ready-made AI company</h2>
        <p>Start from an organization already designed for a business job. Inspect departments, roles, and approvals before you deploy.</p>
        <a className="btn btn-primary" href="#discover">
          Explore companies
        </a>
      </article>
      <article className="company-path">
        <p className="company-kicker">Build AI Company</p>
        <h2>Create your own organization</h2>
        <p>Name the company, choose departments, and deploy onto the same runtime, governance, and Command Center.</p>
        <Link className="btn btn-secondary" to="/companies/build">
          Build my company
        </Link>
      </article>
    </div>
  );
}

function TemplateCard({ template, recommended }: { template: CompanyTemplate; recommended?: boolean }) {
  return (
    <article className={`company-card${recommended ? " company-card-featured" : ""}`}>
      <p className="company-kicker">{template.deployable ? "Ready to deploy" : "Catalog preview"}</p>
      <h2>{template.name}</h2>
      <p className="company-summary">{template.summary}</p>
      <p className="company-muted">{template.purpose}</p>
      <ul className="company-chip-list">
        {(template.departments || []).map((dept) => (
          <li key={dept.key}>{dept.name}</li>
        ))}
      </ul>
      <p className="company-muted">
        {template.deployable
          ? "Deploy creates an isolated company with an AI CEO, departments, and approval rules."
          : template.blockedReason}
      </p>
      <Link className="btn btn-secondary" to={`/companies/${template.templateId}`}>
        Inspect organization
      </Link>
    </article>
  );
}

export function CompaniesHome() {
  const [templates, setTemplates] = useState<CompanyTemplate[]>([]);
  const [mine, setMine] = useState<CompanySnapshot[]>([]);
  const [error, setError] = useState<string | null>(null);
  const recommended = templates.find((row) => row.deployable) || templates[0];

  useEffect(() => {
    listCompanyTemplates()
      .then(setTemplates)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    listCompanies(apiKey())
      .then(setMine)
      .catch(() => setMine([]));
  }, []);

  return (
    <div className="company-page">
      <CompanyNav />
      <header className="company-hero company-hero-start">
        <p className="company-kicker">NARNA · AI Company Platform</p>
        <p className="company-start-kicker">YOUR AI BUSINESS STARTS HERE</p>
        <h1>What do you want your AI company to do?</h1>
        <p>
          Marketing, sales, e-commerce, research, business operations. Hire a ready-made AI team, launch a
          company, or create your own organization. NARNA runs the work under your permissions. AI is not a
          legal entity and does not replace you.
        </p>
        <div className="company-hero-actions">
          <a className="btn btn-primary" href="#discover">
            Explore companies
          </a>
          <Link className="btn btn-secondary" to="/companies/build">
            Build my company
          </Link>
          {mine[0] && (
            <Link className="btn btn-secondary" to={`/company?id=${mine[0].companyId}`}>
              Open command center
            </Link>
          )}
        </div>
      </header>
      {error && <p className="error">{error}</p>}
      <PathCards />
      {mine.length > 0 && (
        <section className="company-panel">
          <h2>Continue operating</h2>
          <div className="company-grid">
            {mine.slice(0, 3).map((row) => (
              <article key={row.companyId} className="company-card">
                <p className="company-kicker">{row.custom ? "Custom company" : "Deployed company"}</p>
                <h2>{row.name}</h2>
                <p className="company-muted">{row.about || row.industry || row.templateId}</p>
                <Link className="btn btn-primary" to={`/company?id=${row.companyId}`}>
                  Command Center
                </Link>
              </article>
            ))}
          </div>
        </section>
      )}
      {recommended && (
        <section className="company-section">
          <h2>Recommended for you</h2>
          <p className="company-muted">One official company is deployable now. Other cards are inspect-only until that runtime is validated.</p>
          <TemplateCard template={recommended} recommended />
        </section>
      )}
      <section id="discover" className="company-section">
        <h2>Ready-to-use company templates</h2>
        <div className="company-grid">
          {templates.map((template) => (
            <TemplateCard key={template.templateId} template={template} />
          ))}
        </div>
      </section>
    </div>
  );
}

export function CompanyInspect() {
  const { templateId } = useParams();
  const navigate = useNavigate();
  const [template, setTemplate] = useState<CompanyTemplate | null>(null);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!templateId) return;
    fetchCompanyTemplate(templateId)
      .then((row) => {
        setTemplate(row);
        setName(row.name);
        setAbout(row.purpose);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, [templateId]);

  const onDeploy = async () => {
    if (!template?.deployable) return;
    setBusy(true);
    setError(null);
    try {
      const company = await deployCompany(
        { templateId: template.templateId, name, about, industry: template.industry },
        apiKey()
      );
      navigate(`/company?id=${company.companyId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  if (!template) {
    return (
      <div className="company-page">
        <CompanyNav />
        <p>{error || "Loading template…"}</p>
      </div>
    );
  }

  const ceo = (template.roles || []).find((role) => role.kind === "ceo");

  return (
    <div className="company-page">
      <CompanyNav />
      <header className="company-hero">
        <p className="company-kicker">
          {template.deployable ? "Hire this company" : "Catalog preview"} · {template.version}
        </p>
        <h1>{template.name}</h1>
        <p>{template.purpose}</p>
        <p className="company-muted">{template.disclaimer}</p>
      </header>
      {error && <p className="error">{error}</p>}
      <ol className="company-lifecycle">
        <li>
          <strong>Hire</strong>
          <span>Inspect capabilities, connectors, and approvals.</span>
        </li>
        <li>
          <strong>Customize</strong>
          <span>Name the company and add business context.</span>
        </li>
        <li>
          <strong>Operate</strong>
          <span>Give the AI CEO an objective and review evidence.</span>
        </li>
        <li>
          <strong>Scale</strong>
          <span>Add work after the first company is running.</span>
        </li>
      </ol>
      <section className="company-panel">
        <h2>Organization</h2>
        <div className="company-org">
          <div className="company-org-ceo">
            <strong>AI CEO</strong>
            <span>{ceo?.name || "Coordinates objectives across departments"}</span>
          </div>
          <div className="company-org-depts">
            {template.departments.map((dept) => (
              <div key={dept.key} className="company-org-dept">
                <strong>{dept.name}</strong>
                <ul>
                  {(dept.responsibilities || []).map((item) => (
                    <li key={item}>{item}</li>
                  ))}
                </ul>
                <p className="company-muted">
                  {(template.roles || [])
                    .filter((role) => role.department === dept.name)
                    .map((role) => role.name)
                    .join(" · ") || "Roles install on deploy"}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>
      <div className="company-split">
        <section className="company-panel">
          <h2>Approvals and connectors</h2>
          <ul>
            {(template.approvalPolicies || []).map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
          <p className="company-muted">
            Required connectors: {(template.requiredConnectors || []).join(", ") || "none"}. Optional:{" "}
            {(template.optionalConnectors || []).join(", ") || "none"}.
          </p>
        </section>
        <section className="company-panel">
          <h2>KPIs and workflow</h2>
          {(template.kpis || []).length === 0 && <p className="company-muted">KPI definitions ship with a deployable company.</p>}
          <ul>
            {(template.kpis || []).map((kpi) => (
              <li key={kpi.kpiId}>
                {kpi.name}
                {kpi.target ? ` · ${kpi.target}` : ""}
              </li>
            ))}
          </ul>
          {(template.workflows || []).map((item) => (
            <p key={item} className="company-muted">
              {item}
            </p>
          ))}
        </section>
      </div>
      {template.deployable ? (
        <section className="company-panel">
          <h2>Deploy this company</h2>
          <p className="company-muted">
            What it can do: research, plan, draft, and report. What you provide: company name and business
            context. External posts, messages, and spend still wait for your approval.
          </p>
          <label>
            Company name
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            Business context
            <textarea value={about} onChange={(e) => setAbout(e.target.value)} rows={3} />
          </label>
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void onDeploy()}>
            {busy ? "Deploying…" : "Deploy company"}
          </button>
        </section>
      ) : (
        <section className="company-panel">
          <h2>Not deployable yet</h2>
          <p className="company-muted">{template.blockedReason}</p>
          <Link className="btn btn-primary" to="/companies/ai-growth-company">
            Inspect AI Growth Company
          </Link>
        </section>
      )}
    </div>
  );
}

export function MyCompanies() {
  const [rows, setRows] = useState<CompanySnapshot[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listCompanies(apiKey())
      .then(setRows)
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);
  return (
    <div className="company-page">
      <CompanyNav />
      <header className="company-hero">
        <p className="company-kicker">My companies</p>
        <h1>Companies you can operate</h1>
        <p>Each company is an isolated instance. Customizing it does not change the published template.</p>
      </header>
      {error && <p className="error">{error}</p>}
      {rows.length === 0 && (
        <section className="company-panel">
          <p>No AI company deployed yet.</p>
          <Link className="btn btn-primary" to="/companies">
            Explore companies
          </Link>
        </section>
      )}
      <div className="company-grid">
        {rows.map((row) => (
          <article key={row.companyId} className="company-card">
            <p className="company-kicker">{row.custom ? "Custom company" : row.templateId}</p>
            <h2>{row.name}</h2>
            <p className="company-muted">{row.about || row.industry || "No business context yet."}</p>
            <p className="company-muted">{(row.departments || []).length} departments</p>
            <Link className="btn btn-primary" to={`/company?id=${row.companyId}`}>
              Command Center
            </Link>
          </article>
        ))}
      </div>
    </div>
  );
}

export function CompanyBuild() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [about, setAbout] = useState("");
  const [departments, setDepartments] = useState("Research\nMarketing\nSales");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const onBuild = async () => {
    setBusy(true);
    setError(null);
    try {
      const company = await deployCompany(
        {
          name,
          industry,
          about,
          departments: departments.split("\n").map((line) => line.trim()).filter(Boolean),
        },
        apiKey()
      );
      navigate(`/company?id=${company.companyId}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="company-page">
      <CompanyNav />
      <header className="company-hero">
        <p className="company-kicker">Build my company</p>
        <h1>Create a custom AI organization</h1>
        <p>Custom companies use the same runtime, departments, and approvals as ready-made companies.</p>
      </header>
      {error && <p className="error">{error}</p>}
      <ol className="company-lifecycle">
        <li>
          <strong>Identity</strong>
          <span>Name, industry, and purpose.</span>
        </li>
        <li>
          <strong>Departments</strong>
          <span>One department per line. Each gets a manager role.</span>
        </li>
        <li>
          <strong>Operate</strong>
          <span>Open the Command Center and assign an objective.</span>
        </li>
      </ol>
      <section className="company-panel">
        <label>
          Company name
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </label>
        <label>
          Industry
          <input value={industry} onChange={(e) => setIndustry(e.target.value)} />
        </label>
        <label>
          Purpose
          <textarea value={about} onChange={(e) => setAbout(e.target.value)} rows={3} />
        </label>
        <label>
          Departments, one per line
          <textarea value={departments} onChange={(e) => setDepartments(e.target.value)} rows={5} />
        </label>
        <button type="button" className="btn btn-primary" disabled={busy || !name.trim()} onClick={() => void onBuild()}>
          {busy ? "Creating…" : "Deploy custom company"}
        </button>
      </section>
    </div>
  );
}

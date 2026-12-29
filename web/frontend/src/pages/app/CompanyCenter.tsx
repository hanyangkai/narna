import { displayDepartment } from "../../lib/departments";
import { FormEvent, lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";
import { AskMarkdown } from "../../components/AskMarkdown";
import { blockedWords } from "../../lib/steps";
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
  getCompanyCustomization,
  patchCompanyDraft,
  publishCompanyCustomization,
  listAgentSkills,
  listApprovals,
  listKnowledgeDocs,
  updateAgentTask,
  updateCompany,
  updateCompanyDepartment,
  type CompanySnapshot,
  type CompanyTemplate,
  type ConnectConnector,
} from "../../api";
import { WorkflowBoard } from "./WorkflowBoard";
import { Num } from "../../components/fx/Num";

const Kanban = lazy(() => import("../../components/dnd/Kanban")) as typeof import("../../components/dnd/Kanban").default;

/** Delegated tasks carry the prompt written for the agent. It is not text for people. */
const AGENT_BRIEF = /objective obj_/;

/** The sections sit on one line that scrolls, so the open one is brought into view. */
function showSection(node: HTMLButtonElement | null) {
  node?.scrollIntoView({ block: "nearest", inline: "nearest" });
}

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
  ["open", "company.task.open"],
  ["active", "company.task.active"],
  ["blocked", "company.task.blocked"],
  ["done", "company.task.done"],
] as const;

const DEFAULT_PURPOSE = "Research the market, plan marketing, draft content, find customers, and report growth.";

function displayAbout(about: string | undefined, t: (key: TranslationKey) => string): string {
  if (!about) return t("company.noDescription");
  return about === DEFAULT_PURPOSE ? t("company.defaultPurpose") : about;
}

function displayIndustry(industry: string | undefined, t: (key: TranslationKey) => string): string {
  if (!industry) return "";
  return industry.toLowerCase() === "growth" ? t("company.industryGrowth") : industry;
}

function statusWords(status: string | undefined, t: (key: TranslationKey) => string): string {
  const raw = String(status || "").toLowerCase();
  if (raw === "deployed" || raw === "live" || raw === "active") return t("company.statusLive");
  if (raw === "blocked" || raw === "failed" || raw === "error") return t("company.statusBlocked");
  if (raw === "running" || raw === "delegated") return t("company.statusWorking");
  if (raw === "done" || raw === "completed") return t("company.task.done");
  if (raw === "open") return t("company.task.open");
  if (raw === "active") return t("company.task.active");
  if (raw === "waiting_approval") return t("company.kpiApprovals");
  return status || t("company.statusReady");
}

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

const TEMPLATE_WORDS: Record<string, [TranslationKey, TranslationKey]> = {
  "online-shop-sales": ["company.shopSalesName", "company.shopSalesSummary"],
  "affiliate-sales": ["company.affiliateName", "company.affiliateSummary"],
  "ai-growth-company": ["company.growthName", "company.growthSummary"],
};

function templateName(template: { templateId: string; name: string }, t: (key: TranslationKey) => string): string {
  const words = TEMPLATE_WORDS[template.templateId];
  return words ? t(words[0]) : template.name;
}

/** One company run costs a few cents at most, so two decimals would show it as zero. */
function usd(value: number): string {
  return `$${value.toFixed(value > 0 && value < 1 ? 4 : 2)}`;
}

function modelName(company: CompanySnapshot, templates: CompanyTemplate[], t: (key: TranslationKey) => string): string {
  if (company.custom || company.templateId === "custom") return t("company.customName");
  const template = templates.find((row) => row.templateId === company.templateId);
  const name = template ? templateName(template, t) : company.templateId || "";
  if (!name || name === "AI Growth Company") return t("company.growthName");
  return name;
}

function agentName(company: CompanySnapshot, skillId?: string | null): string {
  if (!skillId) return "";
  if (company.ceo?.skillId === skillId) return company.ceo.name || "";
  return (company.departments || []).flatMap((row) => row.agents || []).find((row) => row.skillId === skillId)?.name || "";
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

function departmentStatus(company: CompanySnapshot, departmentId: string, agentIds: string[], t: (key: TranslationKey) => string): string {
  const tasks = (company.tasks || []).filter((task) => agentIds.includes(String(task.assignee || "")) || task.title.startsWith(`${(company.departments || []).find((row) => row.departmentId === departmentId)?.name || ""}:`));
  if (tasks.some((task) => task.status === "blocked")) return t("company.dept.review");
  if (tasks.some((task) => task.status === "open" || task.status === "active")) return t("company.dept.working");
  if (tasks.some((task) => task.status === "done")) return t("company.dept.done");
  return agentIds.length ? t("company.dept.idle") : t("company.dept.unstaffed");
}

function activeTaskCount(company: CompanySnapshot, t: (key: TranslationKey) => string): number | string {
  if (!company.tasks) return company.openTaskCount ?? t("company.unavailable");
  return company.tasks.filter((task) => task.status === "open" || task.status === "active").length;
}

function latestActivity(company: CompanySnapshot, t: (key: TranslationKey) => string): string {
  const delegation = company.delegations?.[0];
  if (!delegation) return "";
  return statusWords(delegation.status || "delegated", t);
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
  const [departments, setDepartments] = useState(() => t("company.defaultDepartments"));
  const [editing, setEditing] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [pendingDelete, setPendingDelete] = useState<CompanySnapshot | null>(null);

  const models = useMemo(() => ["all", ...new Set(companies.map((company) => modelName(company, templates, t)))], [companies, templates, t]);
  const visible = companies.filter((company) => {
    const haystack = `${company.name} ${displayAbout(company.about, t)} ${modelName(company, templates, t)}`.toLowerCase();
    if (query.trim() && !haystack.includes(query.trim().toLowerCase())) return false;
    if (model !== "all" && modelName(company, templates, t) !== model) return false;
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
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("company.search")} aria-label={t("company.search")} />
          <select value={model} onChange={(event) => setModel(event.target.value)} aria-label={t("company.allModels")}>
            {models.map((item) => <option key={item} value={item}>{item === "all" ? t("company.allModels") : item}</option>)}
          </select>
        </div>
      </div>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {visible.length === 0 && <p className="app-muted">{companies.length === 0 ? t("company.defaultAppears") : t("company.searchEmpty")}</p>}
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
                  <span className={`app-dash-pill${live ? " is-live" : ""}`}>{live ? t("company.statusLive") : statusWords(status, t)}</span>
                </div>
                <p className="app-muted">{displayAbout(company.about, t)}</p>
                <p className="app-muted">{modelName(company, templates, t)}{company.default ? ` · ${t("company.defaultMark")}` : ""}{displayIndustry(company.industry, t) ? ` · ${displayIndustry(company.industry, t)}` : ""}</p>
                <dl className="app-dash-metrics">
                  <div><dt>{t("company.ceo")}</dt><dd>{company.ceo?.name || t("company.notAssigned")}</dd></div>
                  <div><dt>{t("company.agents")}</dt><dd>{agentCount(company)}</dd></div>
                  <div><dt>{t("company.departments")}</dt><dd>{(company.departments || []).length}</dd></div>
                  <div><dt>{t("company.openTasks")}</dt><dd>{activeTaskCount(company, t)}</dd></div>
                </dl>
                <p className="app-muted">{company.delegations?.[0] ? latestActivity(company, t) : t("company.noDelegated")}</p>
              </button>
              <div className="app-card-actions">
                <button type="button" className="app-card-action app-card-action-primary" onClick={() => onOpen(company.companyId)}>{t("company.openDashboard")}</button>
                <button type="button" className="app-card-action app-card-action-ghost" onClick={() => { setEditing(company.companyId); setEditName(company.name); }}>{t("company.edit")}</button>
                <button type="button" className="app-card-action app-card-action-danger" disabled={Boolean(company.default)} onClick={() => setPendingDelete(company)}>
                  {company.default ? t("company.defaultStays") : t("company.delete")}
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
                  <label>{t("company.editName")}<input value={editName} onChange={(event) => setEditName(event.target.value)} required /></label>
                  <button type="submit" className="app-card-action app-card-action-primary" disabled={busy}>{t("company.saveName")}</button>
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
            <h2 id="delete-company-title">{t("company.deleteTitle").replace("{name}", pendingDelete.name)}</h2>
            <p>{t("company.deleteLead")}</p>
            <div className="app-dialog-actions">
              <button type="button" onClick={() => setPendingDelete(null)}>{t("company.cancel")}</button>
              <button type="button" className="app-primary app-danger" disabled={busy} onClick={() => {
                setBusy(true);
                setError(null);
                void deleteCompany(pendingDelete.companyId, apiKey)
                  .then(() => { setPendingDelete(null); onChanged(); })
                  .catch((err) => setError(paneError(err)))
                  .finally(() => setBusy(false));
              }}>{t("company.deleteCompany")}</button>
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
        {templates.filter((template) => template.deployable).map((template) => (
          <li key={template.templateId}>
            <strong>{templateName(template, t)}</strong>
            <span>{TEMPLATE_WORDS[template.templateId] ? t(TEMPLATE_WORDS[template.templateId][1]) : template.summary}</span>
            <button type="button" className="app-card-action app-card-action-primary" disabled={busy} onClick={() => {
              setBusy(true);
              setError(null);
              void deployCompany({ templateId: template.templateId, name: templateName(template, t) }, apiKey)
                .then(onCreated)
                .catch((err) => setError(paneError(err)))
                .finally(() => setBusy(false));
            }}>{t("company.createFromModel")}</button>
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
  const openCount = activeTaskCount(company, t);
  const working = openCount !== t("company.unavailable") && openCount !== 0 || latest?.status === "running" || latest?.status === "delegated";

  return (
    <div className="app-company-shell">
      <header className="app-company-header">
        <div className="app-company-identity">
          <span className="app-company-avatar" aria-hidden="true">{(company.name || "C").slice(0, 1)}</span>
          <div>
            <h2>{company.name}</h2>
            <p className="app-muted">{company.ceo?.name || t("company.ceo")} · {latest?.status === "blocked" || latest?.status === "failed" ? t("company.statusBlocked") : working ? t("company.statusWorking") : statusWords(company.status, t)}</p>
          </div>
        </div>
        <div className="app-company-header-actions">
          <select aria-label={t("company.switch")} value={company.companyId} onChange={(event) => onSwitch(event.target.value)}>
            {companies.map((row) => <option key={row.companyId} value={row.companyId}>{row.name}</option>)}
          </select>
          <button type="button" className="app-card-action" onClick={() => onSection("ceo")}>{t("company.commandCeo")}</button>
        </div>
      </header>
      <nav className="app-company-nav" aria-label={t("company.kicker")}>
        {COMPANY_SECTIONS.map(([id, label]) => (
          <button key={id} type="button" ref={section === id ? showSection : undefined} className={section === id ? "active" : ""} onClick={() => onSection(id)}>
            {t(label)}
          </button>
        ))}
      </nav>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {section === "overview" && <Overview company={company} apiKey={apiKey} onError={setError} onCompany={onCompany} />}
      {section === "ceo" && <CeoDesk company={company} liveAvailable={liveAvailable} />}
      {section === "organization" && <Organization apiKey={apiKey} company={company} onCompany={onCompany} onError={setError} />}
      {section === "tasks" && <TasksBoard apiKey={apiKey} company={company} onCompany={onCompany} onError={setError} />}
      {section === "workflows" && <CompanyWorkflows apiKey={apiKey} companyId={company.companyId} onError={setError} />}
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
        <p>{displayAbout(company.about, t)}</p>
        <div className="app-dash-kpis">
          <div className="app-dash-kpi"><span>{t("company.ceo")}</span><strong>{company.ceo?.name || t("company.notAssigned")}</strong></div>
          <div className="app-dash-kpi"><span>{t("company.kpiAgents")}</span><strong>{agentCount(company)}</strong></div>
          <div className="app-dash-kpi"><span>{t("company.kpiDepartments")}</span><strong><Num value={(company.departments || []).length} /></strong></div>
          <div className="app-dash-kpi"><span>{t("company.openTasks")}</span><strong><Num value={tasks.filter((task) => task.status === "open" || task.status === "active").length} /></strong></div>
          <div className="app-dash-kpi"><span>{t("company.kpiBlockedTasks")}</span><strong><Num value={tasks.filter((task) => task.status === "blocked").length} /></strong></div>
          <div className="app-dash-kpi"><span>{t("company.kpiApprovals")}</span><strong><Num value={approvals.length} /></strong></div>
          <div className="app-dash-kpi"><span>{t("company.monthCost")}</span><strong>{typeof company.costs?.monthUsd === "number" ? usd(company.costs.monthUsd) : t("company.unavailable")}</strong></div>
        </div>
      </section>
      <section>
        <h3>{t("company.objectives")}</h3>
        {(company.objectives || []).length === 0 && <p className="app-muted">{t("company.noObjectives")}</p>}
        <ul className="app-plain-list">
          {(company.objectives || []).slice(0, 6).map((objective) => (
            <li key={objective.objectiveId}><strong>{objective.title}</strong><span>{statusWords(objective.status || "open", t)} · {t("company.objectiveProgress")}</span></li>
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
                <strong>{displayDepartment(department.name, t)}</strong>
                <span>{(department.agents || []).length} {t("company.deptAgents")} · {departmentStatus(company, department.departmentId, ids, t)}{lead ? ` · ${t("company.deptLead")} ${lead}` : ""}</span>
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
        {approvals.length === 0 && <p className="app-muted">{t("company.noApprovals")}</p>}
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
                }}>{t("company.approve")}</button>
                <button type="button" className="app-card-action" onClick={() => {
                  void decideApproval(approval.approvalId, "deny", apiKey)
                    .then(() => listApprovals(apiKey).then(setApprovals))
                    .catch((err) => onError(paneError(err)));
                }}>{t("company.deny")}</button>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <section>
        <h3>{t("company.activity")}</h3>
        {events.length === 0 && <p className="app-muted">{t("company.noAudit")}</p>}
        <ul className="app-plain-list">
          {events.map((event) => (
            <li key={event.eventId}><strong>{event.kind}</strong><span>{event.ts || t("company.timeMissing")}</span></li>
          ))}
        </ul>
      </section>
      <p className="app-muted">{t("company.overviewLead")}</p>
      <button type="button" className="app-card-action" onClick={() => onCompany(company)}>{t("company.refresh")}</button>
    </div>
  );
}

function CeoDesk({ company, liveAvailable }: { company: CompanySnapshot; liveAvailable: boolean }) {
  const t = useT();
  const latest = company.delegations?.[0];
  return (
    <div className="app-company-body">
      <h3>{t("company.ceoCommand")}</h3>
      <p className="app-muted">{t("company.ceoLead")}</p>
      {!liveAvailable && <p className="app-error-inline" role="status">{t("company.ceoNoModel")}</p>}
      <p><strong>{t("company.currentCeo")}:</strong> {company.ceo?.name || t("company.notAssigned")}</p>
      <h3>{t("company.latest")}</h3>
      {!latest && <p className="app-muted">{t("company.notDelegated")}</p>}
      {latest && (
        <>
          <p>{t("company.runStatus")}: {statusWords(latest.status || "delegated", t)}</p>
          {latest.blockedReason && <p className="app-error-inline">{blockedWords(t, latest.blockedReason)}</p>}
          {!!latest.queued?.shop && <p>{latest.queued.shop} {t("company.queuedShop")} <Link to="/social-business?tab=approvals">{t("company.queuedShopLink")}</Link></p>}
          {!!latest.queued?.affiliate && <p>{latest.queued.affiliate} {t("company.queuedAffiliate")} <Link to="/social-business?tab=af-today">{t("company.queuedAffiliateLink")}</Link></p>}
          {!!latest.queued?.report && <p className="app-muted">{latest.queued.report} {t("company.queuedReport")}</p>}
          <ul className="app-plain-list">
            {(latest.outputs || []).map((output, index) => (
              <li key={`${output.role || "output"}-${index}`}>
                <strong>{displayDepartment(output.title || output.role || t("company.agents"), t)}</strong>
                {output.skipped ? <span>{t("company.skipped")}</span> : null}
                {output.blockedReason ? <span>{blockedWords(t, output.blockedReason)}</span> : null}
                {(output.answer || "").trim() ? <AskMarkdown source={(output.answer || "").trim()} /> : output.blockedReason || output.skipped ? null : <span>{t("company.noResult")}</span>}
              </li>
            ))}
          </ul>
        </>
      )}
      <h3>{t("company.departmentTasks")}</h3>
      {(company.tasks || []).length === 0 && <p className="app-muted">{t("company.noTasks")}</p>}
      <ul className="app-plain-list">
        {(company.tasks || []).slice(0, 12).map((task) => (
          <li key={task.taskId}><strong>{task.title}</strong><span>{statusWords(task.status, t)}{agentName(company, task.assignee) ? ` · ${agentName(company, task.assignee)}` : ""}</span></li>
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
      <p className="app-muted">{t("company.orgLead")}</p>
      <div className="app-org-ceo">
        <strong>{company.ceo?.name || t("company.ceo")}</strong>
        <span>{company.ceo?.skillId || t("company.noCeoSkill")}</span>
      </div>
      {(company.departments || []).map((department) => {
        const assigned = department.agentIds || [];
        return (
          <section key={department.departmentId} className="app-org-dept">
            <div className="app-dash-company-top">
              <label>{t("company.departmentName")}
                <input
                  defaultValue={displayDepartment(department.name, t)}
                  disabled={busy}
                  onBlur={(event) => {
                    const next = event.target.value.trim();
                    if (!next || next === department.name || next === displayDepartment(department.name, t)) return;
                    save(department.departmentId, { name: next });
                  }}
                />
              </label>
              <button type="button" className="app-card-action" disabled={busy} onClick={() => {
                if (!window.confirm(t("company.removeDepartmentConfirm").replace("{name}", displayDepartment(department.name, t)))) return;
                setBusy(true);
                void deleteCompanyDepartment(company.companyId, department.departmentId, apiKey)
                  .then(onCompany)
                  .catch((err) => onError(paneError(err)))
                  .finally(() => setBusy(false));
              }}>{t("company.removeDepartment")}</button>
            </div>
            <label>{t("company.leadAgent")}
              <select aria-label={`${displayDepartment(department.name, t)} ${t("company.leadAgent")}`} value={department.headSkillId || ""} disabled={busy} onChange={(event) => save(department.departmentId, { headSkillId: event.target.value })}>
                <option value="">{t("company.noLead")}</option>
                {skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
              </select>
            </label>
            <ul className="app-plain-list">
              {(department.agents || []).map((agent) => (
                <li key={agent.skillId}>
                  <strong>{agent.name}</strong>
                  <span>{agent.skillId === department.headSkillId ? t("company.deptLead") : t("company.agents")}</span>
                  <button type="button" className="app-card-action" disabled={busy} onClick={() => save(department.departmentId, { agentIds: assigned.filter((id) => id !== agent.skillId) })}>{t("company.removeFromDepartment")}</button>
                </li>
              ))}
            </ul>
            <label>{t("company.addAgent")}
              <select aria-label={`${t("company.addAgent")} ${displayDepartment(department.name, t)}`} defaultValue="" disabled={busy} onChange={(event) => {
                const skillId = event.target.value;
                event.target.value = "";
                if (!skillId || assigned.includes(skillId)) return;
                save(department.departmentId, { agentIds: [...assigned, skillId] });
              }}>
                <option value="">{t("company.chooseAgent")}</option>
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
        <label>{t("company.newDepartment")}<input value={name} onChange={(event) => setName(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>{t("company.addDepartment")}</button>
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

  const agents = (company.departments || []).flatMap((dept) => dept.agents || []);
  const assigneeName = (id?: string | null) => agents.find((agent) => agent.skillId === id)?.name || id;

  // A moved card stays where it was dropped while the server saves it, and goes back if the save fails.
  const [moved, setMoved] = useState<Record<string, string>>({});
  const statusOf = (task: { taskId: string; status: string }) => moved[task.taskId] || task.status;
  const drop = (taskId: string) => setMoved((current) => {
    const { [taskId]: _done, ...rest } = current;
    return rest;
  });

  useEffect(() => { setMoved({}); }, [company.tasks]);

  const move = (taskId: string, status: string) => {
    onError(null);
    setMoved((current) => ({ ...current, [taskId]: status }));
    void updateAgentTask(taskId, { status }, apiKey)
      .then(() => onCompany(company))
      .catch((err) => { drop(taskId); onError(paneError(err)); });
  };

  return (
    <div className="app-company-body">
      <h3>{t("company.tasksProjects")}</h3>
      <p className="app-muted">{t("company.dragTasks")}</p>
      <input className="app-task-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("company.searchTasks")} aria-label={t("company.searchTasks")} />
      <Suspense fallback={<div className="app-kanban" />}>
        <Kanban
          columns={TASK_COLUMNS.map(([id, label]) => ({ id, label: t(label) }))}
          items={tasks}
          idOf={(task) => task.taskId}
          columnOf={statusOf}
          onMove={move}
          render={(task) => (
            <>
              <strong>{task.title}</strong>
              <span>{assigneeName(task.assignee) || t("company.unassigned")}</span>
              {statusOf(task) === "blocked" ? <p>{t("company.taskBlocked")}</p> : task.detail && !AGENT_BRIEF.test(task.detail) ? <p>{task.detail}</p> : null}
              <select value={statusOf(task)} onChange={(event) => move(task.taskId, event.target.value)} aria-label={`${t("company.taskStatus")}: ${task.title}`}>
                {TASK_COLUMNS.map(([id, label]) => <option key={id} value={id}>{t(label)}</option>)}
              </select>
            </>
          )}
        />
      </Suspense>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        if (!title.trim()) return;
        onError(null);
        void createAgentTask({ title: title.trim(), detail: `Company ${company.name}` }, apiKey)
          .then(() => { setTitle(""); onError(t("company.taskCreated")); })
          .catch((err) => onError(paneError(err)));
      }}>
        <label>{t("company.newTask")}<input value={title} onChange={(event) => setTitle(event.target.value)} /></label>
        <button type="submit" className="app-card-action">{t("company.createTask")}</button>
      </form>
      <p className="app-muted">{t("company.taskRetry")}</p>
    </div>
  );
}

function CompanyWorkflows({ apiKey, companyId }: { apiKey: string; companyId: string; onError: (value: string | null) => void }) {
  const t = useT();
  return (
    <div className="app-company-body">
      <p className="app-kicker">{t("workflow.kicker")}</p>
      <h3>{t("company.routines")}</h3>
      <WorkflowBoard apiKey={apiKey} companyId={companyId} />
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
      <p className="app-muted">{t("company.knowledgeLead")}</p>
      <form className="app-form" onSubmit={(event) => { event.preventDefault(); void reload(query); }}>
        <label>{t("company.searchDocs")}<input value={query} onChange={(event) => setQuery(event.target.value)} /></label>
        <button type="submit" className="app-card-action">{t("company.searchDocs")}</button>
      </form>
      <h4>{t("company.savedFromCompany")}</h4>
      {(company.documents || []).length === 0 && <p className="app-muted">{t("company.noCompanyDocs")}</p>}
      <ul className="app-plain-list">
        {(company.documents || []).map((doc) => <li key={doc.docId || doc.title}><strong>{doc.title}</strong><span>{doc.updatedAt || t("workflow.status.saved")}</span></li>)}
      </ul>
      <h4>{t("company.workspaceDocs")}</h4>
      {docs.length === 0 && <p className="app-muted">{t("company.noDocs")}</p>}
      <ul className="app-plain-list">
        {docs.map((doc) => <li key={doc.docId}><strong>{doc.title}</strong><span>{doc.snippet || t("company.noPreview")}</span></li>)}
      </ul>
      <Link to="/knowledge">{t("company.openKnowledge")}</Link>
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
          return <li key={department.departmentId}><strong>{displayDepartment(department.name, t)}</strong><span>{rows.length} {t("company.kpiTasks")} · {rows.filter((task) => task.status === "done").length} {t("company.kpiDone")} · {rows.filter((task) => task.status === "blocked").length} {t("company.kpiBlocked")}</span></li>;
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
  const [cap, setCap] = useState<number | null>(null);
  const [capText, setCapText] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    fetchCosts(apiKey).then(setCosts).catch((err) => onError(paneError(err)));
    getCompanyCustomization(company.companyId, apiKey).then((row) => {
      const value = row.published.rules?.monthlyBudgetUsd ?? null;
      setCap(value);
      setCapText(value == null ? "" : String(value));
    }).catch((err) => onError(paneError(err)));
  }, [apiKey, company.companyId, onError]);

  const saveCap = async () => {
    const typed = capText.trim().replace(",", ".");
    const value = typed === "" ? null : Number(typed);
    if (value != null && !(Number.isFinite(value) && value >= 0)) {
      onError(t("company.budgetBad"));
      return;
    }
    setBusy(true);
    onError(null);
    try {
      const current = await getCompanyCustomization(company.companyId, apiKey);
      // Publishing sends the whole draft, so someone else's unfinished changes must not go out with the cap.
      if (current.draft) {
        onError(t("company.budgetDraft"));
        return;
      }
      await patchCompanyDraft(company.companyId, apiKey, { baseVersion: current.baseVersion, rules: { monthlyBudgetUsd: value } });
      await publishCompanyCustomization(company.companyId, apiKey);
      setCap(value);
    } catch (err) {
      onError(paneError(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="app-company-body">
      <h3>{t("company.budgetUsage")}</h3>
      <p className="app-muted">{t("company.budgetLead")}</p>
      <div className="app-dash-kpis">
        <div className="app-dash-kpi"><span>{t("company.monthCost")}</span><strong>{typeof company.costs?.monthUsd === "number" ? usd(company.costs.monthUsd) : t("company.unavailable")}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.actualCost")}</span><strong>{costs?.actualAvailable && costs.actualUsd != null ? `$${costs.actualUsd.toFixed(2)}` : t("company.unavailable")}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.billedRuns")}</span><strong>{costs?.count ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.promptTokens")}</span><strong>{costs?.promptTokens ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.completionTokens")}</span><strong>{costs?.completionTokens ?? "—"}</strong></div>
        <div className="app-dash-kpi"><span>{t("company.budgetCap")}</span><strong>{cap == null ? t("company.notConfigured") : usd(cap)}</strong></div>
      </div>
      <form className="app-form" onSubmit={(event) => { event.preventDefault(); void saveCap(); }}>
        <label>{t("company.budgetInput")}<input inputMode="decimal" value={capText} placeholder={t("company.budgetNone")} onChange={(event) => setCapText(event.target.value)} /></label>
        <button type="submit" className="app-card-action app-card-action-primary" disabled={busy}>{t("company.budgetSave")}</button>
      </form>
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
  const [about, setAbout] = useState(company.about === DEFAULT_PURPOSE ? t("company.defaultPurpose") : (company.about || ""));
  const [industry, setIndustry] = useState(displayIndustry(company.industry, t) || company.industry || "");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    setName(company.name);
    setAbout(company.about === DEFAULT_PURPOSE ? t("company.defaultPurpose") : (company.about || ""));
    setIndustry(displayIndustry(company.industry, t) || company.industry || "");
  }, [company, t]);
  return (
    <div className="app-company-body">
      <h3>{t("company.companySettings")}</h3>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        setBusy(true);
        onError(null);
        void updateCompany(company.companyId, { name: name.trim(), about: about.trim(), industry: industry.trim() === t("company.industryGrowth") ? "growth" : industry.trim() }, apiKey)
          .then(onCompany)
          .catch((err) => onError(paneError(err)))
          .finally(() => setBusy(false));
      }}>
        <label>{t("company.name")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
        <label>{t("company.description")}<textarea value={about} onChange={(event) => setAbout(event.target.value)} rows={3} /></label>
        <label>{t("company.industry")}<input value={industry} onChange={(event) => setIndustry(event.target.value)} /></label>
        <button type="submit" className="app-card-action" disabled={busy}>{t("company.saveSettings")}</button>
      </form>
      <p className="app-muted">{t("company.workspaceNote")}</p>
      <Link to="/settings">{t("company.openWorkspaceSettings")}</Link>
    </div>
  );
}

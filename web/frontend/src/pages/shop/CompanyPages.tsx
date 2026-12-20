import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  createCompanyObjective,
  delegateCompanyObjective,
  deployCompany,
  fetchCompany,
  fetchCompanyTemplate,
  fetchWorkforce,
  listCompanies,
  listCompanyTemplates,
  updateCompany,
  type CompanySnapshot,
  type CompanyTemplate,
} from "../../api";
import { Card, errMsg, Notice } from "./ui";

type Goto = (tab: string, extra?: Record<string, string>) => void;

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function useCompanyId() {
  const [params] = useSearchParams();
  const fromUrl = params.get("id") || "";
  const [companyId, setCompanyId] = useState(fromUrl);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (fromUrl) {
      setCompanyId(fromUrl);
      return;
    }
    listCompanies(apiKey())
      .then((rows) => {
        if (rows[0]) setCompanyId(rows[0].companyId);
      })
      .catch((e) => setError(errMsg(e)));
  }, [fromUrl]);

  return { companyId, error, setError };
}

export function CompanyHirePage({ goto }: { goto: Goto }) {
  const [templates, setTemplates] = useState<CompanyTemplate[]>([]);
  const [mine, setMine] = useState<CompanySnapshot[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listCompanyTemplates()
      .then(setTemplates)
      .catch((e) => setError(errMsg(e)));
    listCompanies(apiKey())
      .then(setMine)
      .catch(() => setMine([]));
  }, []);

  const recommended = templates.find((row) => row.deployable);

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <div className="shop-grid shop-grid-2">
        <Card title="Thuê công ty AI">
          <p className="shop-muted">Dùng tổ chức đã thiết kế sẵn. Xem phòng ban và duyệt trước khi triển khai.</p>
          {recommended && (
            <button type="button" className="btn btn-primary" onClick={() => goto("company_inspect", { template: recommended.templateId })}>
              Mở {recommended.name}
            </button>
          )}
        </Card>
        <Card title="Dựng công ty riêng">
          <p className="shop-muted">Đặt tên, chọn phòng ban, rồi vận hành trong cùng trung tâm điều hành.</p>
          <button type="button" className="btn btn-secondary" onClick={() => goto("company_build")}>
            Dựng công ty
          </button>
        </Card>
      </div>
      {mine[0] && (
        <Card title="Đang vận hành" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("company_mine")}>Tất cả</button>}>
          <button type="button" className="btn btn-primary" onClick={() => goto("company_command", { id: mine[0].companyId })}>
            Mở {mine[0].name}
          </button>
        </Card>
      )}
      <div className="shop-agent-grid">
        {templates.map((template) => (
          <article key={template.templateId} className="shop-agent-card">
            <span className="shop-kicker">{template.deployable ? "Triển khai được" : "Xem trước"}</span>
            <strong>{template.name}</strong>
            <p className="shop-muted">{template.summary}</p>
            <button type="button" className="btn btn-secondary" onClick={() => goto("company_inspect", { template: template.templateId })}>
              Xem tổ chức
            </button>
          </article>
        ))}
      </div>
    </div>
  );
}

export function CompanyInspectPage({ goto }: { goto: Goto }) {
  const [params] = useSearchParams();
  const templateId = params.get("template") || "ai-growth-company";
  const [template, setTemplate] = useState<CompanyTemplate | null>(null);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetchCompanyTemplate(templateId)
      .then((row) => {
        setTemplate(row);
        setName(row.name);
        setAbout(row.purpose);
      })
      .catch((e) => setError(errMsg(e)));
  }, [templateId]);

  const deploy = async () => {
    if (!template?.deployable) return;
    setBusy(true);
    setError(null);
    try {
      const company = await deployCompany(
        { templateId: template.templateId, name, about, industry: template.industry },
        apiKey(),
      );
      goto("company_command", { id: company.companyId });
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  if (!template) return <p className="shop-muted">{error || "Đang tải mẫu công ty…"}</p>;

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <Card title={template.name}>
        <p>{template.purpose}</p>
        <p className="shop-muted">{template.disclaimer}</p>
      </Card>
      <div className="shop-agent-grid">
        {template.departments.map((dept) => (
          <article key={dept.key} className="shop-agent-card">
            <strong>{dept.name}</strong>
            <p className="shop-muted">{dept.responsibilities?.join(" · ")}</p>
          </article>
        ))}
      </div>
      {template.deployable ? (
        <Card title="Triển khai công ty này">
          <div className="shop-form-row">
            <input aria-label="Tên công ty" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <textarea aria-label="Bối cảnh kinh doanh" rows={3} value={about} onChange={(e) => setAbout(e.target.value)} />
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void deploy()}>
            {busy ? "Đang triển khai…" : "Triển khai công ty"}
          </button>
        </Card>
      ) : (
        <Notice kind="info">{template.blockedReason || "Mẫu này chưa triển khai được."}</Notice>
      )}
    </div>
  );
}

export function CompanyBuildPage({ goto }: { goto: Goto }) {
  const [name, setName] = useState("");
  const [industry, setIndustry] = useState("");
  const [about, setAbout] = useState("");
  const [departments, setDepartments] = useState("Nghiên cứu\nMarketing\nNội dung\nBán hàng");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const deploy = async () => {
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
        apiKey(),
      );
      goto("company_command", { id: company.companyId });
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <Card title="Dựng công ty AI">
        <div className="shop-form-row">
          <input aria-label="Tên công ty" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên công ty" />
          <input aria-label="Ngành" value={industry} onChange={(e) => setIndustry(e.target.value)} placeholder="Ngành" />
        </div>
        <textarea aria-label="Bối cảnh kinh doanh" rows={3} value={about} onChange={(e) => setAbout(e.target.value)} placeholder="Công ty làm gì" />
        <textarea aria-label="Phòng ban" rows={5} value={departments} onChange={(e) => setDepartments(e.target.value)} />
        <button type="button" className="btn btn-primary" disabled={busy || !name.trim()} onClick={() => void deploy()}>
          {busy ? "Đang tạo…" : "Tạo và mở trung tâm điều hành"}
        </button>
      </Card>
    </div>
  );
}

export function CompanyMinePage({ goto }: { goto: Goto }) {
  const [rows, setRows] = useState<CompanySnapshot[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listCompanies(apiKey())
      .then(setRows)
      .catch((e) => setError(errMsg(e)));
  }, []);
  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      {rows.length === 0 && (
        <Card title="Chưa có công ty">
          <button type="button" className="btn btn-primary" onClick={() => goto("company")}>
            Thuê công ty
          </button>
        </Card>
      )}
      <div className="shop-agent-grid">
        {rows.map((row) => (
          <article key={row.companyId} className="shop-agent-card">
            <strong>{row.name}</strong>
            <p className="shop-muted">{row.about || row.industry || "Chưa có bối cảnh"}</p>
            <button type="button" className="btn btn-primary" onClick={() => goto("company_command", { id: row.companyId })}>
              Trung tâm điều hành
            </button>
          </article>
        ))}
      </div>
    </div>
  );
}

export function CompanyCommandPage({ goto }: { goto: Goto }) {
  const { companyId, error, setError } = useCompanyId();
  const [company, setCompany] = useState<CompanySnapshot | null>(null);
  const [name, setName] = useState("");
  const [about, setAbout] = useState("");

  useEffect(() => {
    if (!companyId) return;
    fetchCompany(companyId, apiKey())
      .then((row) => {
        setCompany(row);
        setName(row.name);
        setAbout(row.about || "");
      })
      .catch((e) => setError(errMsg(e)));
  }, [companyId]);

  if (!companyId) {
    return (
      <Card title="Chưa có công ty">
        <p className="shop-muted">Thuê hoặc dựng một công ty trước khi mở trung tâm điều hành.</p>
        <button type="button" className="btn btn-primary" onClick={() => goto("company")}>
          Thuê công ty
        </button>
      </Card>
    );
  }
  if (!company) return <p className="shop-muted">{error || "Đang tải công ty…"}</p>;

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <div className="shop-command">
        <div className="shop-command-card"><span className="shop-kicker">Phòng ban</span><strong>{company.departments?.length || 0}</strong></div>
        <div className="shop-command-card"><span className="shop-kicker">Việc đang mở</span><strong>{company.openTaskCount || 0}</strong></div>
        <div className="shop-command-card"><span className="shop-kicker">Chờ duyệt</span><strong>{company.pendingApprovalCount || 0}</strong></div>
      </div>
      <div className="shop-pagehead-actions">
        <button type="button" className="btn btn-primary" onClick={() => goto("company_ceo", { id: company.companyId })}>Giao mục tiêu cho AI CEO</button>
        <button type="button" className="btn btn-secondary" onClick={() => goto("company_org", { id: company.companyId })}>Sơ đồ tổ chức</button>
        <button type="button" className="btn btn-secondary" onClick={() => goto("social")}>Mạng xã hội</button>
        <button type="button" className="btn btn-secondary" onClick={() => goto("helpers")}>Agent phụ</button>
      </div>
      <Card title="Bối cảnh công ty">
        <input aria-label="Tên công ty" value={name} onChange={(e) => setName(e.target.value)} />
        <textarea aria-label="Bối cảnh" rows={3} value={about} onChange={(e) => setAbout(e.target.value)} />
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            void updateCompany(company.companyId, { name, about }, apiKey())
              .then(setCompany)
              .catch((e) => setError(errMsg(e)));
          }}
        >
          Lưu
        </button>
      </Card>
      <Card title="Việc công ty">
        {(company.tasks || []).length === 0 && <p className="shop-muted">Chưa có việc. Giao mục tiêu cho AI CEO.</p>}
        <ul className="shop-list">
          {(company.tasks || []).map((task) => (
            <li key={task.taskId}>
              <span><strong>{task.title}</strong><div className="shop-muted">{task.status}</div></span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function CompanyOrgPage({ goto }: { goto: Goto }) {
  const { companyId, error, setError } = useCompanyId();
  const [company, setCompany] = useState<CompanySnapshot | null>(null);
  useEffect(() => {
    if (!companyId) return;
    fetchCompany(companyId, apiKey()).then(setCompany).catch((e) => setError(errMsg(e)));
  }, [companyId]);
  if (!company) return <p className="shop-muted">{error || "Đang tải sơ đồ…"}</p>;
  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <Card title="AI CEO">
        <p className="shop-muted">Điều phối mục tiêu. Không tự cấp quyền mới.</p>
      </Card>
      <div className="shop-agent-grid">
        {(company.departments || []).map((dept) => (
          <article key={dept.departmentId || dept.name} className="shop-agent-card">
            <strong>{dept.name}</strong>
            {(dept.agents || []).map((agent) => (
              <p key={agent.skillId || agent.name} className="shop-muted">{agent.name}</p>
            ))}
          </article>
        ))}
      </div>
    </div>
  );
}

export function CompanyCeoPage({ goto }: { goto: Goto }) {
  const { companyId, error, setError } = useCompanyId();
  const [company, setCompany] = useState<CompanySnapshot | null>(null);
  const [title, setTitle] = useState("Lập kế hoạch tăng trưởng 90 ngày");
  const [detail, setDetail] = useState("Nghiên cứu, soạn thảo và báo cáo. Không đăng bài và không chi tiền.");
  const [busy, setBusy] = useState(false);
  const [runNote, setRunNote] = useState<string | null>(null);

  const reload = () => {
    if (!companyId) return;
    fetchCompany(companyId, apiKey()).then(setCompany).catch((e) => setError(errMsg(e)));
  };
  useEffect(reload, [companyId]);

  const delegate = async () => {
    if (!companyId) return;
    setBusy(true);
    setError(null);
    try {
      const objective = await createCompanyObjective(companyId, { title, detail }, apiKey());
      const result = await delegateCompanyObjective(companyId, { objectiveId: objective.objectiveId, runWorkforce: true }, apiKey());
      setCompany(result.company);
      const runId = result.company.delegations?.[result.company.delegations.length - 1]?.workforceRunId;
      if (runId) {
        const run = await fetchWorkforce(runId, apiKey());
        setRunNote(`Đội ngũ: ${run.status || "đã bắt đầu"}`);
      }
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  if (!companyId) {
    return (
      <Card title="Chưa có công ty">
        <button type="button" className="btn btn-primary" onClick={() => goto("company")}>Thuê công ty</button>
      </Card>
    );
  }

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <Card title="Giao mục tiêu">
        <input aria-label="Mục tiêu" value={title} onChange={(e) => setTitle(e.target.value)} />
        <textarea aria-label="Ràng buộc" rows={3} value={detail} onChange={(e) => setDetail(e.target.value)} />
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void delegate()}>
          {busy ? "Đang giao việc…" : "Nhờ AI CEO lập kế hoạch và giao việc"}
        </button>
        {runNote && <p className="shop-muted">{runNote}</p>}
      </Card>
      <Card title="Việc đã giao">
        {(company?.tasks || []).length === 0 && <p className="shop-muted">Chưa có việc phòng ban.</p>}
        <ul className="shop-list">
          {(company?.tasks || []).map((task) => (
            <li key={task.taskId}>
              <span><strong>{task.title}</strong><div className="shop-muted">{task.detail}</div></span>
              <span className="shop-muted">{task.status}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

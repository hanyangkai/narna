import { useMemo, useState } from "react";
import { api, fmtTime, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Goto = (tab: string, extra?: Record<string, string>) => void;
type OpenAgent = (ref: string) => void;

type CustomAgent = {
  id: number;
  name: string;
  purpose: string;
  instructions: string;
  skill_key: string;
  skill_name: string;
  enabled: boolean;
  created_at: string | null;
};
type SkillRow = { key: string; name: string; agent: string; trigger?: string; enabled?: boolean };
type TaskRow = {
  id: number;
  title: string;
  detail: string;
  status: string;
  due_at: string | null;
  assignee_name: string;
  assignee_agent_id: number | null;
};
type ActivityItem = { id: string; title: string; detail: string; at: string | null; tab: string };
type ApprovalRow = { id: number; title: string; status: string };
type RunRow = { id: number; skill_key: string; input_text: string; reply: string; status?: string; created_at: string };

const BUILTIN_AGENTS = [
  { key: "sales", name: "Bán hàng" },
  { key: "care", name: "Chăm sóc khách hàng" },
] as const;

function statusLabel(enabled: boolean, openTasks: number): { label: string; tone: "ok" | "warn" | "muted" } {
  if (!enabled) return { label: "Tắt", tone: "muted" };
  if (openTasks > 0) return { label: "Đang có việc", tone: "warn" };
  return { label: "Sẵn sàng", tone: "ok" };
}

function builtinFromSkills(skills: SkillRow[] | undefined) {
  return BUILTIN_AGENTS.map((agent) => ({
    ...agent,
    skills: (skills ?? []).filter((skill) => skill.agent === agent.key),
  }));
}

export function AgentHome({
  shop,
  overview,
  role,
  goto,
  openAgent,
}: {
  shop: ShopSummary;
  overview: Overview;
  role?: string;
  goto: Goto;
  openAgent: OpenAgent;
}) {
  const agents = useAsync(() => api<{ agents: CustomAgent[]; skills: SkillRow[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const tasks = useAsync(() => api<{ tasks: TaskRow[] }>(`/shops/${shop.id}/tasks`), [shop.id]);
  const activity = useAsync(() => api<{ items: ActivityItem[] }>(`/shops/${shop.id}/activity`), [shop.id]);
  const workforce = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ agents: { key: string; name: string; skills: string[] }[]; runs: RunRow[] }>(`/shops/${shop.id}/workforce`)),
    [shop.id, role],
  );
  const skills = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ skills: SkillRow[] }>(`/shops/${shop.id}/skills`)),
    [shop.id, role],
  );
  const approvals = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ approvals: ApprovalRow[] }>(`/shops/${shop.id}/approvals`)),
    [shop.id, role],
  );

  const openTasks = (tasks.data?.tasks ?? []).filter((task) => task.status !== "done");
  const doneTasks = (tasks.data?.tasks ?? []).filter((task) => task.status === "done");
  const assigned = openTasks.filter((task) => task.assignee_agent_id);
  const pending = (approvals.data?.approvals ?? []).filter((row) => row.status === "pending");
  const custom = agents.data?.agents ?? [];
  const builtins = workforce.data?.agents ?? builtinFromSkills(agents.data?.skills).map((agent) => ({ key: agent.key, name: agent.name, skills: agent.skills.map((skill) => skill.key) }));
  const connected = overview.pages.some((page) => page.status === "connected");
  const enabledAgents = custom.filter((agent) => agent.enabled).length + builtins.length;
  const recentRuns = workforce.data?.runs ?? [];

  const next = [
    !connected ? { label: "Kết nối kênh bán hàng đầu tiên", tab: "channels" } : null,
    custom.length === 0 && role !== "staff" ? { label: "Tạo agent từ một kỹ năng có sẵn", tab: "templates" } : null,
    openTasks.length === 0 ? { label: "Giao việc đầu tiên", tab: "tasks" } : { label: "Điều phối việc đã giao cho agent", tab: "command" },
    pending.length > 0 ? { label: `${pending.length} bài đang chờ duyệt`, tab: "approvals" } : null,
    overview.needs_human > 0 ? { label: `${overview.needs_human} hội thoại cần người`, tab: "inbox" } : null,
    { label: "Mở không gian kinh doanh", tab: "overview" },
  ].filter((item): item is { label: string; tab: string } => item !== null);

  return (
    <div className="shop-stack">
      <section className="shop-home-hero">
        <div>
          <p className="shop-kicker">{shop.name}</p>
          <h2>Đội ngũ AI sẵn sàng làm việc.</h2>
          <p className="shop-muted">Gặp agent, giao việc và xem lần chạy thật. Không gian kinh doanh mở khi bạn cần xử lý đơn, khách và nội dung.</p>
        </div>
        <div className="shop-pagehead-actions">
          {role !== "staff" && (
            <button type="button" className="btn btn-primary" onClick={() => goto("templates")}>Tạo agent</button>
          )}
          <button type="button" className="btn btn-secondary" onClick={() => goto("tasks")}>Giao việc</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("command")}>Điều phối</button>
        </div>
      </section>

      <div className="shop-command">
        <button type="button" className="shop-command-card" onClick={() => goto("company")}>
          <span className="shop-kicker">Công ty AI</span>
          <strong>Mở</strong>
          <span className="shop-muted">Thuê, dựng và điều hành công ty trong cùng app</span>
        </button>
        <button type="button" className="shop-command-card" onClick={() => goto("social")}>
          <span className="shop-kicker">Mạng xã hội</span>
          <strong>Mở</strong>
          <span className="shop-muted">Page, nội dung, hộp thư, bình luận và lịch đăng</span>
        </button>
        <button type="button" className="shop-command-card" onClick={() => goto("helpers")}>
          <span className="shop-kicker">Agent phụ</span>
          <strong>{enabledAgents}</strong>
          <span className="shop-muted">Agent chuyên môn: nghiên cứu, nội dung, bán hàng, phân tích</span>
        </button>
      </div>

      <div className="shop-home-kpis">
        <Card title="Agent đang bật"><div className="shop-stat">{enabledAgents}</div><p className="shop-muted">{custom.length} agent shop tạo</p></Card>
        <Card title="Việc đang mở"><div className="shop-stat">{openTasks.length}</div><p className="shop-muted">{doneTasks.length} việc đã xong</p></Card>
        <Card title="Chờ duyệt"><div className="shop-stat">{role === "staff" ? "—" : pending.length}</div><p className="shop-muted">{role === "staff" ? "Nhân viên không duyệt bài" : "Bài chờ người duyệt"}</p></Card>
        <Card title="Cần hỗ trợ"><div className={`shop-stat ${overview.needs_human ? "shop-stat-alert" : ""}`}>{overview.needs_human}</div><p className="shop-muted">Hội thoại bot đã chuyển người</p></Card>
      </div>

      {(agents.error || tasks.error || activity.error) && <Notice kind="error">{agents.error || tasks.error || activity.error}</Notice>}

      <Card title="Agent" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("agents")}>Agent của tôi</button>}>
        {agents.loading && <p className="shop-muted">Đang tải agent…</p>}
        <div className="shop-agent-grid">
          {builtins.map((agent) => {
            const rows = (skills.data?.skills ?? []).filter((skill) => agent.skills.includes(skill.key));
            const enabled = rows.length === 0 || rows.some((skill) => skill.enabled !== false);
            const status = statusLabel(enabled, 0);
            const last = recentRuns.find((run) => agent.skills.includes(run.skill_key));
            return (
              <article key={agent.key} className="shop-agent-card">
                <div className="shop-agent-card-top">
                  <span className="shop-agent-mark" aria-hidden>{agent.name.slice(0, 1)}</span>
                  <Badge tone={status.tone}>{status.label}</Badge>
                </div>
                <strong>{agent.name}</strong>
                <p className="shop-muted">Agent sẵn có · {agent.skills.length} kỹ năng</p>
                <p className="shop-muted">{last ? `Lần chạy gần nhất: ${last.skill_key}` : "Chưa có lần chạy kỹ năng"}</p>
                <button type="button" className="shop-link" onClick={() => openAgent(`builtin:${agent.key}`)}>Mở agent</button>
              </article>
            );
          })}
          {custom.map((agent) => {
            const mine = openTasks.filter((task) => task.assignee_agent_id === agent.id);
            const status = statusLabel(agent.enabled, mine.length);
            const last = recentRuns.find((run) => run.skill_key === agent.skill_key);
            return (
              <article key={agent.id} className="shop-agent-card">
                <div className="shop-agent-card-top">
                  <span className="shop-agent-mark" aria-hidden>{agent.name.slice(0, 1)}</span>
                  <Badge tone={status.tone}>{status.label}</Badge>
                </div>
                <strong>{agent.name}</strong>
                <p className="shop-muted">{agent.skill_name || agent.skill_key}</p>
                <p className="shop-muted">{mine[0]?.title || "Chưa có việc mở"}</p>
                {last && <p className="shop-muted">Lần chạy gần nhất: {last.skill_key}</p>}
                <button type="button" className="shop-link" onClick={() => openAgent(`custom:${agent.id}`)}>Mở agent</button>
              </article>
            );
          })}
        </div>
      </Card>

      <div className="shop-two-col">
        <Card title="Việc đang mở" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("tasks")}>Công việc</button>}>
          {openTasks.length === 0 && <p className="shop-muted">Chưa có việc đang mở.</p>}
          <ul className="shop-list">
            {openTasks.slice(0, 6).map((task) => (
              <li key={task.id}>
                <span>
                  <strong>{task.title}</strong>
                  <div className="shop-muted">{task.assignee_name || "Chưa giao người"}{task.assignee_agent_id ? " · đã giao agent" : " · chưa giao agent"}</div>
                </span>
                <Badge tone="warn">Đang mở</Badge>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Chờ duyệt" actions={role !== "staff" ? <button type="button" className="btn btn-secondary" onClick={() => goto("approvals")}>Duyệt</button> : undefined}>
          {role === "staff" && <p className="shop-muted">Nhân viên không xem hàng chờ duyệt bài.</p>}
          {role !== "staff" && pending.length === 0 && <p className="shop-muted">Không có bài chờ duyệt.</p>}
          <ul className="shop-list">
            {pending.slice(0, 5).map((row) => (
              <li key={row.id}>
                <button type="button" className="shop-link" onClick={() => goto("approvals")}>{row.title}</button>
                <Badge tone="warn">Chờ duyệt</Badge>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      <Card title="Việc nên làm tiếp">
        <ul className="shop-list">
          {next.map((item) => (
            <li key={item.tab + item.label}>
              <button type="button" className="shop-link" onClick={() => goto(item.tab)}>{item.label}</button>
            </li>
          ))}
        </ul>
      </Card>

      {role !== "staff" && (
        <Card title="Lần chạy agent" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("runs")}>Mở nhật ký</button>}>
          {recentRuns.length === 0 && <p className="shop-muted">Chưa có lần chạy kỹ năng.</p>}
          <ul className="shop-list">
            {recentRuns.slice(0, 6).map((run) => (
              <li key={run.id}>
                <span>
                  <strong>{run.skill_key || "Không khớp"}</strong>
                  <div className="shop-muted">{run.input_text}</div>
                </span>
                <span className="shop-muted">{fmtTime(run.created_at)}</span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Hoạt động workspace" actions={role !== "staff" ? <button type="button" className="btn btn-secondary" onClick={() => goto("runs")}>Nhật ký</button> : undefined}>
        {activity.data?.items.length === 0 && <p className="shop-muted">Chưa có hoạt động.</p>}
        <ul className="shop-list">
          {activity.data?.items.slice(0, 8).map((item) => (
            <li key={item.id}>
              <span>
                <strong>{item.title}</strong>
                <div className="shop-muted">{item.detail}</div>
              </span>
              <span className="shop-muted">{fmtTime(item.at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function TemplatesPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<{ skills: SkillRow[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const [name, setName] = useState("");
  const [skill, setSkill] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    setSaved(null);
    try {
      await api(`/shops/${shop.id}/agents`, { method: "POST", json: { name, skill_key: skill, purpose: name, instructions: "" } });
      setSaved(name);
      setName("");
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Mẫu từ kỹ năng đang có">
        <p className="shop-muted">Đây là kỹ năng Nana đã chạy được. Tạo agent từ mẫu không thêm mô hình hay công cụ mới.</p>
        {data.loading && <p className="shop-muted">Đang tải mẫu…</p>}
        {data.error && <Notice kind="error">{data.error}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        {saved && <Notice kind="ok">Đã tạo agent {saved}. <button type="button" className="shop-link" onClick={() => goto("agents")}>Mở danh sách</button></Notice>}
        <div className="shop-agent-grid">
          {data.data?.skills.map((item) => (
            <article key={item.key} className={`shop-agent-card ${skill === item.key ? "shop-agent-card-on" : ""}`}>
              <strong>{item.name}</strong>
              <p className="shop-muted">{item.agent === "care" ? "Chăm sóc khách hàng" : "Bán hàng"}</p>
              <button type="button" className="btn btn-secondary" onClick={() => setSkill(item.key)}>{skill === item.key ? "Đã chọn mẫu" : "Dùng mẫu này"}</button>
            </article>
          ))}
        </div>
        <div className="shop-form-row">
          <input aria-label="Tên agent" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên agent" />
          <button type="button" className="btn btn-primary" disabled={!name.trim() || !skill} onClick={create}>Tạo agent</button>
        </div>
        {!skill && <p className="shop-muted">Chọn một mẫu trước khi tạo agent.</p>}
      </Card>
    </div>
  );
}

export function AgentDetailPage({
  shop,
  agentRef,
  role,
  goto,
}: {
  shop: ShopSummary;
  agentRef: string;
  role?: string;
  goto: Goto;
}) {
  const agents = useAsync(() => api<{ agents: CustomAgent[]; skills: SkillRow[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const tasks = useAsync(() => api<{ tasks: TaskRow[] }>(`/shops/${shop.id}/tasks`), [shop.id]);
  const workforce = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ agents: { key: string; name: string; skills: string[] }[]; skills: SkillRow[]; runs: RunRow[] }>(`/shops/${shop.id}/workforce`)),
    [shop.id, role],
  );
  const skills = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ skills: SkillRow[] }>(`/shops/${shop.id}/skills`)),
    [shop.id, role],
  );
  const knowledge = useAsync(() => api<{ knowledge: { products?: unknown[]; faq?: unknown[] } }>(`/shops/${shop.id}/knowledge`), [shop.id]);
  const health = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ channels: { title: string; status: string }[]; marketplaces: { title: string; status: string }[] }>(`/shops/${shop.id}/integrations/health`)),
    [shop.id, role],
  );
  const memory = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ documents: unknown[]; decisions: unknown[] }>(`/shops/${shop.id}/memory`)),
    [shop.id, role],
  );
  const session = useAsync(() => api<{ role: string; permissions: Record<string, string[]>; require_post_approval: boolean }>(`/shops/${shop.id}/session`), [shop.id]);
  const [error, setError] = useState<string | null>(null);

  const customId = agentRef.startsWith("custom:") ? Number(agentRef.slice(7)) : null;
  const builtinKey = agentRef.startsWith("builtin:") ? agentRef.slice(8) : "";
  const custom = agents.data?.agents.find((agent) => agent.id === customId) ?? null;
  const builtinSkills = (agents.data?.skills ?? []).filter((skill) => skill.agent === builtinKey);
  const builtin = workforce.data?.agents.find((agent) => agent.key === builtinKey)
    ?? (builtinKey && builtinSkills.length > 0
      ? { key: builtinKey, name: BUILTIN_AGENTS.find((agent) => agent.key === builtinKey)?.name || builtinKey, skills: builtinSkills.map((skill) => skill.key) }
      : null);

  const relatedTasks = useMemo(
    () => (tasks.data?.tasks ?? []).filter((task) => customId !== null && task.assignee_agent_id === customId),
    [tasks.data, customId],
  );
  const relatedRuns = (workforce.data?.runs ?? []).filter((run) => {
    if (custom) return run.skill_key === custom.skill_key;
    if (builtin) return builtin.skills.includes(run.skill_key);
    return false;
  });

  const toggle = async () => {
    if (!custom) return;
    setError(null);
    try {
      await api(`/shops/${shop.id}/agents/${custom.id}`, { method: "PATCH", json: { enabled: !custom.enabled } });
      agents.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  if (agents.loading) return <p className="shop-muted">Đang tải…</p>;
  if (!custom && !builtin) {
    return (
      <Card title="Không thấy agent">
        <p className="shop-muted">Agent này không còn trong workspace, hoặc tài khoản không xem được agent sẵn có.</p>
        <button type="button" className="btn btn-secondary" onClick={() => goto("agents")}>Về danh sách</button>
      </Card>
    );
  }

  const title = custom?.name || builtin?.name || "Agent";
  const skillKeys = custom ? [custom.skill_key] : builtin?.skills ?? [];

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      <Card
        title={title}
        actions={custom && role !== "staff" ? (
          <button type="button" className="btn btn-secondary" onClick={toggle}>{custom.enabled ? "Tắt agent" : "Bật agent"}</button>
        ) : undefined}
      >
        <p>{custom?.purpose || custom?.instructions || "Agent sẵn có của Nana, chạy các kỹ năng bán hàng hoặc chăm sóc."}</p>
        <ul className="shop-list">
          <li><span>Loại</span><span>{custom ? "Agent shop tạo" : "Agent sẵn có"}</span></li>
          <li><span>Trạng thái</span><Badge tone={custom ? (custom.enabled ? "ok" : "muted") : "ok"}>{custom ? (custom.enabled ? "Đang bật" : "Tắt") : "Sẵn sàng"}</Badge></li>
          <li><span>Kỹ năng</span><span>{custom?.skill_name || skillKeys.join(", ")}</span></li>
          <li><span>Mô hình</span><span>Dùng bộ chạy kỹ năng của shop. Không có cấu hình mô hình riêng cho từng agent.</span></li>
        </ul>
        {custom?.instructions && <p className="shop-muted">{custom.instructions}</p>}
      </Card>
      <Card title="Quyền, kiến thức và kết nối">
        <p className="shop-muted">Agent dùng kiến thức shop và kênh đã kết nối qua kỹ năng đang gắn. Quyền là quyền của người đang đăng nhập, không có bộ quyền riêng cho từng agent.</p>
        <ul className="shop-list">
          <li><span>Vai trò hiện tại</span><span>{session.data?.role || role || "owner"}</span></li>
          <li><span>Quyền vai trò</span><span>{(session.data?.permissions[session.data.role] || []).join(", ") || "Đang tải"}</span></li>
          <li><span>Duyệt bài trước khi đăng</span><span>{session.data?.require_post_approval ? "Bắt buộc" : "Không bắt buộc"}</span></li>
          <li><span>Kiến thức shop</span><span>{knowledge.data ? `${knowledge.data.knowledge.products?.length ?? 0} sản phẩm · ${knowledge.data.knowledge.faq?.length ?? 0} FAQ` : "Đang tải"}</span></li>
          {role !== "staff" && <li><span>Bộ nhớ workspace</span><span>{memory.data ? `${memory.data.documents.length} tài liệu · ${memory.data.decisions.length} quyết định` : "Đang tải"}</span></li>}
        </ul>
        <div className="shop-pagehead-actions">
          <button type="button" className="shop-link" onClick={() => goto("knowledge")}>Mở kiến thức</button>
          {role !== "staff" && <button type="button" className="shop-link" onClick={() => goto("memory")}>Mở quyết định</button>}
          {role !== "staff" && <button type="button" className="shop-link" onClick={() => goto("health")}>Mở kết nối</button>}
        </div>
        {role === "staff" && <p className="shop-muted">Nhân viên không xem bảng sức khỏe kết nối.</p>}
        {role !== "staff" && (
          <ul className="shop-list">
            {(health.data?.channels ?? []).concat(health.data?.marketplaces ?? []).map((item) => (
              <li key={item.title}>
                <span>{item.title}</span>
                <Badge tone={item.status === "connected" || item.status === "enabled" ? "ok" : "muted"}>{item.status === "connected" || item.status === "enabled" ? "Đã kết nối" : item.status === "attention" ? "Cần kiểm tra" : "Chưa kết nối"}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
      <Card title="Kỹ năng và công cụ">
        <ul className="shop-list">
          {skillKeys.map((key) => {
            const skill = skills.data?.skills.find((row) => row.key === key) || agents.data?.skills.find((row) => row.key === key);
            return (
              <li key={key}>
                <span><strong>{skill?.name || key}</strong><div className="shop-muted">{skill?.trigger || "Kỹ năng đang gắn"}</div></span>
                {skill && "enabled" in skill && <Badge tone={skill.enabled === false ? "muted" : "ok"}>{skill.enabled === false ? "Tắt" : "Bật"}</Badge>}
              </li>
            );
          })}
        </ul>
        <button type="button" className="shop-link" onClick={() => goto("skills")}>Mở kỹ năng</button>
      </Card>
      <Card title="Việc được giao" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("tasks")}>Giao việc</button>}>
        {relatedTasks.length === 0 && <p className="shop-muted">{custom ? "Chưa có việc giao cho agent này." : "Agent sẵn có nhận việc qua kỹ năng và hội thoại, không qua danh sách việc nội bộ."}</p>}
        <ul className="shop-list">
          {relatedTasks.map((task) => (
            <li key={task.id}>
              <span><strong>{task.title}</strong><div className="shop-muted">{task.detail || "Không có mô tả"}</div></span>
              <Badge tone={task.status === "done" ? "ok" : "warn"}>{task.status === "done" ? "Xong" : "Đang mở"}</Badge>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Lịch sử chạy">
        {role === "staff" && <p className="shop-muted">Nhân viên không xem nhật ký chạy kỹ năng.</p>}
        {role !== "staff" && relatedRuns.length === 0 && <p className="shop-muted">Chưa có lần chạy kỹ năng cho agent này.</p>}
        <ul className="shop-list">
          {relatedRuns.map((run) => (
            <li key={run.id}>
              <span>
                <strong>{run.skill_key}</strong>
                <div className="shop-muted">{run.input_text}</div>
                <div>{run.reply}</div>
              </span>
              <span className="shop-muted">{fmtTime(run.created_at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function AgentsRoster({ shop, openAgent, goto }: { shop: ShopSummary; openAgent: OpenAgent; goto: Goto }) {
  const custom = useAsync(() => api<{ agents: CustomAgent[]; skills: SkillRow[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const builtins = builtinFromSkills(custom.data?.skills);
  return (
    <Card title="Agent trong workspace" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("templates")}>Mẫu agent</button>}>
      <div className="shop-agent-grid">
        {builtins.map((agent) => (
          <article key={agent.key} className="shop-agent-card">
            <strong>{agent.name}</strong>
            <p className="shop-muted">Agent sẵn có · {agent.skills.length} kỹ năng</p>
            <button type="button" className="shop-link" onClick={() => openAgent(`builtin:${agent.key}`)}>Mở agent</button>
          </article>
        ))}
        {custom.data?.agents.map((agent) => (
          <article key={agent.id} className="shop-agent-card">
            <strong>{agent.name}</strong>
            <p className="shop-muted">{agent.skill_name} · {agent.enabled ? "Đang bật" : "Tắt"}</p>
            <button type="button" className="shop-link" onClick={() => openAgent(`custom:${agent.id}`)}>Mở agent</button>
          </article>
        ))}
      </div>
    </Card>
  );
}

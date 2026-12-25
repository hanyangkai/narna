import { useEffect, useState } from "react";
import { api, channelLabel, fmtTime, vnd, type ChannelInfo, type Knowledge, type Overview, type Product, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync } from "./ui";
import { taskIsOverdue, taskStatusLabel, toTaskDueAt } from "./taskState";
import type { Dashboard } from "./crmApi";

type Goto = (tab: string) => void;

export function TasksPage({ shop, role, goto }: { shop: ShopSummary; role?: string; goto?: Goto }) {
  const tasks = useAsync(() => api<{ tasks: TaskRow[] }>(`/shops/${shop.id}/tasks`), [shop.id]);
  const members = useAsync(() => api<{ members: MemberRow[] }>(`/shops/${shop.id}/members`), [shop.id]);
  const agents = useAsync(() => api<{ agents: { id: number; name: string }[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const projects = useAsync(() => api<{ projects: { id: number; name: string }[] }>(`/shops/${shop.id}/projects`), [shop.id]);
  const approvals = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ approvals: { id: number; title: string; status: string }[] }>(`/shops/${shop.id}/approvals`)),
    [shop.id, role],
  );
  const [title, setTitle] = useState("");
  const [assignee, setAssignee] = useState("");
  const [agentId, setAgentId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [detail, setDetail] = useState("");
  const [due, setDue] = useState("");
  const [selected, setSelected] = useState<number | null>(null);
  const [filter, setFilter] = useState<"all" | "unassigned" | "agent" | "overdue">("all");
  const [error, setError] = useState<string | null>(null);
  const [runNote, setRunNote] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/tasks`, {
        method: "POST",
        json: {
          title,
          detail,
          assignee_id: assignee ? Number(assignee) : null,
          assignee_agent_id: agentId ? Number(agentId) : null,
          project_id: projectId ? Number(projectId) : null,
          due_at: toTaskDueAt(due),
        },
      });
      setTitle("");
      setDetail("");
      setDue("");
      tasks.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const setStatus = async (id: number, status: "open" | "done") => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/tasks/${id}`, { method: "PATCH", json: { status } });
      tasks.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Việc mới">
        {error && <Notice kind="error">{error}</Notice>}
        <div className="shop-form-row">
          <input aria-label="Tên việc" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Việc cần làm" />
          <input aria-label="Mô tả việc" value={detail} onChange={(e) => setDetail(e.target.value)} placeholder="Mô tả việc" />
          <input aria-label="Hạn việc" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
          <select aria-label="Người phụ trách" value={assignee} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">Chưa giao</option>
            {members.data?.members.map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
          <select aria-label="Agent phụ trách" value={agentId} onChange={(e) => setAgentId(e.target.value)}>
            <option value="">Không giao agent</option>
            {agents.data?.agents.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
          <select aria-label="Dự án" value={projectId} onChange={(e) => setProjectId(e.target.value)}>
            <option value="">Không thuộc dự án</option>
            {projects.data?.projects.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
          <button type="button" className="btn btn-primary" disabled={!title.trim()} onClick={create}>Thêm việc</button>
        </div>
      </Card>
      {role !== "staff" && (
        <Card title="Chờ người duyệt" actions={goto ? <button type="button" className="btn btn-secondary" onClick={() => goto("approvals")}>Mở duyệt</button> : undefined}>
          {(approvals.data?.approvals.filter((row) => row.status === "pending").length ?? 0) === 0 && <p className="shop-muted">Không có bài chờ duyệt. Việc nội bộ không có bước duyệt riêng.</p>}
          <ul className="shop-list">
            {approvals.data?.approvals.filter((row) => row.status === "pending").map((row) => (
              <li key={row.id}>
                <span>{row.title}</span>
                <Badge tone="warn">Chờ duyệt</Badge>
              </li>
            ))}
          </ul>
        </Card>
      )}
      <Card
        title="Việc đang mở"
        actions={
          <div className="shop-pagehead-actions">
            <button type="button" className={`btn btn-secondary ${filter === "all" ? "shop-filter-on" : ""}`} onClick={() => setFilter("all")}>Tất cả</button>
            <button type="button" className={`btn btn-secondary ${filter === "unassigned" ? "shop-filter-on" : ""}`} onClick={() => setFilter("unassigned")}>Chưa giao agent</button>
            <button type="button" className={`btn btn-secondary ${filter === "agent" ? "shop-filter-on" : ""}`} onClick={() => setFilter("agent")}>Đã giao agent</button>
            <button type="button" className={`btn btn-secondary ${filter === "overdue" ? "shop-filter-on" : ""}`} onClick={() => setFilter("overdue")}>Quá hạn</button>
          </div>
        }
      >
        {tasks.error && <Notice kind="error">{tasks.error}</Notice>}
        {error && <Notice kind="error">{error}</Notice>}
        {runNote && <Notice kind="ok">{runNote}</Notice>}
        {(tasks.data?.tasks.filter((task) => task.status !== "done").length ?? 0) === 0 && <p className="shop-muted">Chưa có việc đang mở.</p>}
        <ul className="shop-list">
          {tasks.data?.tasks.filter((task) => task.status !== "done" && (filter === "all" || (filter === "overdue" ? taskIsOverdue(task.status, task.due_at) : filter === "agent" ? Boolean(task.assignee_agent_id) : !task.assignee_agent_id))).map((task) => (
            <li key={task.id}>
              <span>
                <button type="button" className="shop-link" onClick={() => setSelected(task.id)}>{task.title}</button>
                <div className="shop-muted">{task.assignee_name || "Chưa giao"}{task.assignee_agent_id ? " · đã giao agent" : ""}{task.due_at ? ` · ${fmtTime(task.due_at)}` : ""}</div>
                {task.detail && <div className="shop-muted">{task.detail}</div>}
              </span>
              <span className="shop-post-actions">
                <Badge tone={task.status === "done" ? "ok" : "warn"}>{taskStatusLabel(task.status, task.due_at)}</Badge>
                <button type="button" className="btn btn-secondary" onClick={() => setStatus(task.id, task.status === "done" ? "open" : "done")}>
                  {task.status === "done" ? "Mở lại" : "Xong"}
                </button>
                {task.assignee_agent_id ? (
                  <button type="button" className="btn btn-secondary" onClick={async () => {
                    setError(null);
                    setRunNote(null);
                    try {
                      await api(`/shops/${shop.id}/tasks/${task.id}/run-agent`, { method: "POST" });
                      setRunNote("Agent đã chạy kỹ năng gắn với việc này. Kết quả được ghi vào mô tả việc.");
                      tasks.reload();
                    } catch (e) {
                      setError(errMsg(e));
                    }
                  }}>Chạy agent</button>
                ) : null}
              </span>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Việc đã xong">
        {(tasks.data?.tasks.filter((task) => task.status === "done").length ?? 0) === 0 && <p className="shop-muted">Chưa có việc đã xong.</p>}
        <ul className="shop-list">
          {tasks.data?.tasks.filter((task) => task.status === "done").map((task) => (
            <li key={task.id}>
              <span>
                <button type="button" className="shop-link" onClick={() => setSelected(task.id)}>{task.title}</button>
                <div className="shop-muted">{task.assignee_name || "Chưa giao"}</div>
              </span>
              <button type="button" className="btn btn-secondary" onClick={() => setStatus(task.id, "open")}>Mở lại</button>
            </li>
          ))}
        </ul>
      </Card>
      {selected !== null && (() => {
        const task = tasks.data?.tasks.find((row) => row.id === selected);
        if (!task) return null;
        return (
          <Card title="Chi tiết việc" actions={<button type="button" className="btn btn-secondary" onClick={() => setSelected(null)}>Đóng</button>}>
            <p><strong>{task.title}</strong></p>
            <p className="shop-muted">{task.detail || "Không có mô tả."}</p>
            <ul className="shop-list">
              <li><span>Trạng thái</span><span>{taskStatusLabel(task.status, task.due_at)}</span></li>
              <li><span>Hạn</span><span>{task.due_at ? fmtTime(task.due_at) : "Không đặt hạn"}</span></li>
              <li><span>Người phụ trách</span><span>{task.assignee_name || "Chưa giao"}</span></li>
              <li><span>Agent</span><span>{task.assignee_agent_id ? agents.data?.agents.find((agent) => agent.id === task.assignee_agent_id)?.name || "Đã giao agent" : "Chưa giao agent"}</span></li>
            </ul>
            <p className="shop-muted">Hệ thống chỉ lưu việc đang mở hoặc đã xong. Lần chạy agent được ghi vào mô tả việc và nhật ký kỹ năng.</p>
            {task.assignee_agent_id && task.status !== "done" && (
              <button type="button" className="btn btn-secondary" onClick={async () => {
                setError(null);
                setRunNote(null);
                try {
                  await api(`/shops/${shop.id}/tasks/${task.id}/run-agent`, { method: "POST" });
                  setRunNote("Agent đã chạy kỹ năng gắn với việc này.");
                  tasks.reload();
                } catch (e) {
                  setError(errMsg(e));
                }
              }}>Chạy agent</button>
            )}
          </Card>
        );
      })()}
    </div>
  );
}

export function TeamPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<MembersPayload>(`/shops/${shop.id}/members`), [shop.id]);
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [role, setRole] = useState("staff");
  const [error, setError] = useState<string | null>(null);

  const add = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/members`, { method: "POST", json: { name, email, role, status: "invited" } });
      setName("");
      setEmail("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const remove = async (id: number) => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/members/${id}`, { method: "DELETE" });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Thêm thành viên">
        {error && <Notice kind="error">{error}</Notice>}
        {data.data?.login_note && <p className="shop-muted">{data.data.login_note}</p>}
        <div className="shop-form-row">
          <input aria-label="Tên thành viên" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên" />
          <input aria-label="Email thành viên" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email" />
          <select aria-label="Vai trò" value={role} onChange={(e) => setRole(e.target.value)}>
            <option value="staff">Nhân viên</option>
            <option value="manager">Quản lý</option>
          </select>
          <button type="button" className="btn btn-primary" disabled={!name.trim()} onClick={add}>Thêm</button>
        </div>
      </Card>
      <Card title="Thành viên">
        <ul className="shop-list">
          {data.data?.members.map((m) => (
            <li key={m.id}>
              <span>
                <strong>{m.name}</strong>
                <div className="shop-muted">{m.email || "Chưa có email"} · {roleLabel(m.role)}</div>
              </span>
              <span className="shop-post-actions">
                <Badge tone={m.role === "owner" ? "info" : "muted"}>{m.status === "invited" ? "Đã mời" : "Đang làm"}</Badge>
                {m.role !== "owner" && (
                  <button type="button" className="btn btn-secondary" onClick={() => remove(m.id)}>Xóa</button>
                )}
              </span>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Quyền theo vai trò">
        <ul className="shop-list">
          {data.data && Object.entries(data.data.permissions).map(([key, lines]) => (
            <li key={key}>
              <strong>{roleLabel(key)}</strong>
              <span className="shop-muted">{lines.join(" · ")}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function AccountsPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const pages = useAsync(() => api<{ pages: { id: number; name: string; page_id: string; status: string }[] }>(`/shops/${shop.id}/pages`), [shop.id]);
  const channels = useAsync(() => api<{ channels: ChannelInfo[] }>(`/shops/${shop.id}/channels`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title="Facebook Page" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("channels")}>Quản lý kênh</button>}>
        {pages.data?.pages.length === 0 && <p className="shop-muted">Chưa kết nối Page.</p>}
        <ul className="shop-list">
          {pages.data?.pages.map((p) => (
            <li key={p.id}><span>{p.name || p.page_id}</span><Badge tone={p.status === "connected" ? "ok" : "warn"}>{p.status}</Badge></li>
          ))}
        </ul>
      </Card>
      <Card title="Kênh mạng xã hội">
        <ul className="shop-list">
          {channels.data?.channels.map((c) => (
            <li key={c.key}>
              <span>{c.title}</span>
              <Badge tone={c.status === "connected" ? "ok" : c.status === "needs_reauth" ? "warn" : "muted"}>{c.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function CalendarPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<{ posts: PostRow[] }>(`/shops/${shop.id}/posts`), [shop.id]);
  const scheduled = (data.data?.posts ?? []).filter((p) => p.status === "scheduled" && p.scheduled_at);
  const groups = new Map<string, PostRow[]>();
  for (const post of scheduled) {
    const day = new Date(post.scheduled_at as string).toLocaleDateString("vi-VN");
    groups.set(day, [...(groups.get(day) ?? []), post]);
  }
  return (
    <Card title="Lịch đăng bài" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("social")}>Soạn bài</button>}>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {scheduled.length === 0 && <p className="shop-muted">Chưa có bài nào được lên lịch.</p>}
      {[...groups.entries()].map(([day, posts]) => (
        <div key={day} className="shop-cal-day">
          <strong>{day}</strong>
          <ul className="shop-list">
            {posts.map((p) => (
              <li key={p.id}>
                <span>{p.message.slice(0, 120) || "Bài trống"}</span>
                <span className="shop-muted">{fmtTime(p.scheduled_at)}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </Card>
  );
}

export function SocialStatsPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<SocialStats>(`/shops/${shop.id}/analytics/social`), [shop.id]);
  const s = data.data;
  return (
    <div className="shop-grid">
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <Stat label="Bài đã đăng" value={s?.posts.published} />
      <Stat label="Bài lên lịch" value={s?.posts.scheduled} />
      <Stat label="Bình luận đã trả lời" value={s?.comments.replied} />
      <Stat label="Hội thoại" value={s?.inbox.conversations} />
      <Card title="Hội thoại theo kênh" className="shop-span-2">
        <ul className="shop-list">
          {s?.inbox.by_channel.map((row) => (
            <li key={row.channel}><span>{channelLabel(row.channel)}</span><strong>{row.count}</strong></li>
          ))}
        </ul>
      </Card>
      <Card title="Bình luận 30 ngày">
        <div className="shop-stat">{s?.comments.last_30_days ?? "—"}</div>
        <p className="shop-muted">{s?.comments.needs_human ?? 0} bình luận cần người</p>
      </Card>
    </div>
  );
}

export function AgentsPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<Workforce>(`/shops/${shop.id}/workforce`), [shop.id]);
  return (
    <div className="shop-stack">
      {data.data?.agents.map((agent) => (
        <Card key={agent.key} title={agent.name} actions={<button type="button" className="btn btn-secondary" onClick={() => goto("skills")}>Kỹ năng</button>}>
          <ul className="shop-list">
            {agent.skills.map((key) => {
              const skill = data.data?.skills.find((s) => s.key === key);
              return <li key={key}><span><strong>{skill?.name || key}</strong><div className="shop-muted">{skill?.trigger}</div></span></li>;
            })}
          </ul>
        </Card>
      ))}
    </div>
  );
}

export function RunsPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<Workforce>(`/shops/${shop.id}/workforce`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title="Lần chạy kỹ năng">
        <p className="shop-muted">Mỗi lần chủ shop chạy thử kỹ năng được ghi lại tại đây.</p>
        {data.data?.runs.length === 0 && <p className="shop-muted">Chưa có lần chạy thử.</p>}
        <ul className="shop-list">
          {data.data?.runs.map((run) => (
            <li key={run.id}>
              <span>
                <strong>{run.skill_key || "Không khớp"}</strong>
                <div className="shop-muted">{run.input_text}</div>
                <div>{run.reply}</div>
              </span>
              <span className="shop-muted">{fmtTime(run.created_at)}</span>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Bot đã trả lời khách">
        {data.data?.bot_replies.length === 0 && <p className="shop-muted">Chưa có câu trả lời bot trên kênh thật.</p>}
        <ul className="shop-list">
          {data.data?.bot_replies.map((row) => (
            <li key={row.id}>
              <span>
                <strong>{row.customer_name || "Khách"} · {channelLabel(row.channel)}</strong>
                <div>{row.text}</div>
              </span>
              <span className="shop-muted">{fmtTime(row.created_at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function SalesPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<Dashboard>(`/shops/${shop.id}/dashboard`), [shop.id]);
  const k = data.data?.kpis;
  return (
    <div className="shop-stack">
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <div className="shop-grid">
        <Stat label="Doanh thu" value={k ? vnd(k.revenue) : undefined} />
        <Stat label="Đơn" value={k?.orders} />
        <Stat label="Giá trị đơn TB" value={k ? vnd(k.avg_order_value) : undefined} />
      </div>
      <Card title="Sản phẩm bán chạy">
        <ul className="shop-list">
          {data.data?.top_products.map((p) => (
            <li key={p.name}><span>{p.name}</span><span>{p.qty} · {vnd(p.revenue)}</span></li>
          ))}
        </ul>
        {data.data?.top_products.length === 0 && <p className="shop-muted">Chưa có đơn trong kỳ.</p>}
      </Card>
    </div>
  );
}

export function MarketingPage({ shop }: { shop: ShopSummary }) {
  const social = useAsync(() => api<SocialStats>(`/shops/${shop.id}/analytics/social`), [shop.id]);
  const ads = useAsync(() => api<{ summary?: Record<string, unknown> }>(`/shops/${shop.id}/ads/summary`).catch(() => null), [shop.id]);
  return (
    <div className="shop-stack">
      <SocialStatsPage shop={shop} />
      <Card title="Quảng cáo">
        {ads.data ? <p className="shop-muted">Tóm tắt quảng cáo đã tải. Mở trang Quảng cáo để xem chi tiết và bản nháp.</p> : <p className="shop-muted">Chưa có tài khoản quảng cáo hoặc gói chưa gồm quảng cáo.</p>}
        <p className="shop-muted">Page đã kết nối: {social.data?.pages_connected ?? "—"}</p>
      </Card>
    </div>
  );
}

export function HealthPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<Health>(`/shops/${shop.id}/integrations/health`), [shop.id]);
  const groups: [string, HealthRow[] | undefined][] = [
    ["Kênh", data.data?.channels],
    ["Sàn", data.data?.marketplaces],
    ["TikTok Shop", data.data?.tiktok],
    ["Vận chuyển", data.data?.shipping],
    ["Tiện ích", data.data?.addons],
  ];
  return (
    <div className="shop-stack">
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {groups.map(([title, rows]) => (
        <Card key={title} title={title} actions={<button type="button" className="btn btn-secondary" onClick={() => goto(title === "Tiện ích" ? "addons" : "channels")}>Mở</button>}>
          {(!rows || rows.length === 0) && <p className="shop-muted">Chưa có kết nối.</p>}
          <ul className="shop-list">
            {rows?.map((row) => (
              <li key={`${title}-${row.key}-${row.title}`}>
                <span>{row.title}</span>
                <Badge tone={okStatus(row.status) ? "ok" : row.status === "not_connected" || row.status === "disabled" ? "muted" : "warn"}>{row.status}</Badge>
              </li>
            ))}
          </ul>
        </Card>
      ))}
    </div>
  );
}

export function FaqPage({ shop }: { shop: ShopSummary }) {
  return <KnowledgeSlice shop={shop} mode="faq" />;
}

export function PoliciesPage({ shop }: { shop: ShopSummary }) {
  return <KnowledgeSlice shop={shop} mode="policies" />;
}

export function WorkspaceSettingsPage({ shop, overview, reloadOverview }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void }) {
  const [name, setName] = useState(shop.name);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => setName(shop.name), [shop.name]);

  const save = async () => {
    setError(null);
    setMsg(null);
    try {
      await api(`/shops/${shop.id}`, { method: "PATCH", json: { name } });
      setMsg("Đã lưu tên shop.");
      reloadOverview();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Workspace">
        {error && <Notice kind="error">{error}</Notice>}
        {msg && <Notice kind="ok">{msg}</Notice>}
        <Field label="Tên shop">
          <input value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <button type="button" className="btn btn-primary" disabled={!name.trim() || name.trim() === shop.name} onClick={save}>Lưu tên</button>
        <ul className="shop-list">
          <li><span>Gói</span><span>{overview.plan.name} <Badge tone="info">{shop.effective_plan}</Badge></span></li>
          <li><span>Chế độ</span><Badge tone={overview.mode === "live" ? "ok" : "info"}>{overview.mode === "live" ? "Hoạt động thật" : "Thử nghiệm"}</Badge></li>
          <li><span>Page đã kết nối</span><span>{overview.pages.filter((p) => p.status === "connected").length}</span></li>
        </ul>
      </Card>
    </div>
  );
}

export function ProductsEditor({ shop }: { shop: ShopSummary }) {
  const loaded = useAsync(() => api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`), [shop.id]);
  const skuData = useAsync(() => api<{ skus: Record<string, string> }>(`/shops/${shop.id}/product-skus`), [shop.id]);
  const [products, setProducts] = useState<Product[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (loaded.data && skuData.data) {
      setProducts(loaded.data.knowledge.products.map((p) => ({ ...p, sku: skuData.data?.skus[p.name] || "" })));
    }
  }, [loaded.data, skuData.data]);

  const save = async () => {
    if (!loaded.data || !products) return;
    setError(null);
    setSaved(false);
    try {
      const skus: Record<string, string> = {};
      for (const p of products) if (p.name.trim() && p.sku?.trim()) skus[p.name.trim()] = p.sku.trim();
      await api(`/shops/${shop.id}/knowledge`, { method: "PUT", json: { knowledge: { ...loaded.data.knowledge, products } } });
      await api(`/shops/${shop.id}/product-skus`, { method: "PUT", json: { skus } });
      setSaved(true);
      loaded.reload();
      skuData.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  if (!products) return <p className="shop-muted">{loaded.error ?? "Đang tải…"}</p>;
  const patch = (i: number, next: Partial<Product>) => setProducts(products.map((p, j) => (j === i ? { ...p, ...next } : p)));

  return (
    <Card title="Sản phẩm" actions={<button type="button" className="btn btn-secondary" onClick={() => setProducts([...products, { name: "", price: null, old_price: null, unit: "", note: "", aliases: [], combos: [], stock: null, cost: null, sku: "" }])}>+ Thêm</button>}>
      <p className="shop-muted">Danh mục này là nguồn giá bot dùng khi tư vấn và chốt đơn. SKU là mã nội bộ, không đổi cách bot khớp tên. Giá vốn chỉ dùng để tính lãi cho chủ shop, bot không nói với khách.</p>
      {error && <Notice kind="error">{error}</Notice>}
      {saved && <Notice kind="ok">Đã lưu sản phẩm.</Notice>}
      <div className="shop-table-wrap">
        <table className="shop-table">
          <thead><tr><th>Tên</th><th>SKU</th><th>Giá</th><th>Giá vốn</th><th>Tồn</th><th></th></tr></thead>
          <tbody>
            {products.map((p, i) => (
              <tr key={i}>
                <td><input aria-label="Tên sản phẩm" value={p.name} onChange={(e) => patch(i, { name: e.target.value })} /></td>
                <td><input aria-label="SKU" value={p.sku || ""} onChange={(e) => patch(i, { sku: e.target.value })} /></td>
                <td><input aria-label="Giá" inputMode="numeric" value={p.price ?? ""} onChange={(e) => patch(i, { price: digits(e.target.value) })} /></td>
                <td><input aria-label="Giá vốn" inputMode="numeric" value={p.cost ?? ""} onChange={(e) => patch(i, { cost: digits(e.target.value) })} /></td>
                <td><input aria-label="Tồn" inputMode="numeric" value={typeof p.stock === "number" ? p.stock : ""} onChange={(e) => patch(i, { stock: digits(e.target.value) })} /></td>
                <td><button type="button" className="shop-x" aria-label="Xóa sản phẩm" onClick={() => setProducts(products.filter((_, j) => j !== i))}>✕</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <button type="button" className="btn btn-primary" onClick={save}>Lưu sản phẩm</button>
    </Card>
  );
}

export function AutomationRules({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<AutomationPayload>(`/shops/${shop.id}/automations`), [shop.id]);
  const [name, setName] = useState("");
  const [trigger, setTrigger] = useState("new_order");
  const [action, setAction] = useState("create_task");
  const [condition, setCondition] = useState("always");
  const [conditionValue, setConditionValue] = useState("");
  const [every, setEvery] = useState("day");
  const [hour, setHour] = useState("8");
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/automations`, {
        method: "POST",
        json: {
          name,
          trigger,
          action,
          config: {
            condition,
            condition_value: conditionValue ? Number(conditionValue) : 0,
            every,
            hour: Number(hour) || 8,
          },
        },
      });
      setName("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const toggle = async (id: number, enabled: boolean) => {
    await api(`/shops/${shop.id}/automations/${id}`, { method: "PATCH", json: { enabled: !enabled } });
    data.reload();
  };

  return (
    <div className="shop-stack">
      <Card title="Luồng tự động">
        <p className="shop-muted">Mỗi luồng đi từ sự kiện, qua điều kiện, rồi tới hành động. Mỗi sự kiện chỉ chạy một lần.</p>
        {error && <Notice kind="error">{error}</Notice>}
        <div className="shop-flow" aria-label="Các bước luồng">
          <label className="shop-flow-step">
            <span>1. Sự kiện</span>
            <select aria-label="Sự kiện" value={trigger} onChange={(e) => setTrigger(e.target.value)}>
              {data.data?.triggers.map((t) => <option key={t.key} value={t.key}>{t.label}</option>)}
            </select>
          </label>
          <span className="shop-flow-arrow" aria-hidden>→</span>
          <label className="shop-flow-step">
            <span>2. Điều kiện</span>
            <select aria-label="Điều kiện" value={condition} onChange={(e) => setCondition(e.target.value)}>
              {(data.data?.conditions ?? [{ key: "always", label: "Luôn chạy" }]).map((c) => <option key={c.key} value={c.key}>{c.label}</option>)}
            </select>
            {condition !== "always" && (
              <input aria-label="Ngưỡng điều kiện" inputMode="numeric" value={conditionValue} onChange={(e) => setConditionValue(e.target.value)} placeholder="Ngưỡng" />
            )}
          </label>
          <span className="shop-flow-arrow" aria-hidden>→</span>
          <label className="shop-flow-step">
            <span>3. Hành động</span>
            <select aria-label="Hành động" value={action} onChange={(e) => setAction(e.target.value)}>
              {(data.data?.actions ?? [{ key: "create_task", label: "Tạo việc nội bộ" }]).map((a) => <option key={a.key} value={a.key}>{a.label}</option>)}
            </select>
          </label>
        </div>
        {trigger === "schedule" && (
          <div className="shop-form-row">
            <select aria-label="Chu kỳ" value={every} onChange={(e) => setEvery(e.target.value)}>
              <option value="day">Mỗi ngày</option>
              <option value="hour">Mỗi giờ</option>
            </select>
            <input aria-label="Giờ chạy" inputMode="numeric" value={hour} onChange={(e) => setHour(e.target.value)} />
          </div>
        )}
        <div className="shop-form-row">
          <input aria-label="Tên luật" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên luồng" />
          <button type="button" className="btn btn-primary" disabled={!name.trim()} onClick={create}>Thêm luồng</button>
        </div>
        <ul className="shop-list">
          {data.data?.automations.map((rule) => (
            <li key={rule.id}>
              <span>
                <strong>{rule.name}</strong>
                <div className="shop-flow shop-flow-saved">
                  <span className="shop-flow-step">{rule.trigger_label}</span>
                  <span className="shop-flow-arrow" aria-hidden>→</span>
                  <span className="shop-flow-step">{rule.config?.condition && rule.config.condition !== "always" ? `${rule.config.condition} ${rule.config.condition_value ?? ""}` : "Luôn chạy"}</span>
                  <span className="shop-flow-arrow" aria-hidden>→</span>
                  <span className="shop-flow-step">{rule.action_label}</span>
                </div>
              </span>
              <button type="button" className="btn btn-secondary" onClick={() => toggle(rule.id, rule.enabled)}>{rule.enabled ? "Tắt" : "Bật"}</button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Lần chạy luật">
        {data.data?.runs.length === 0 && <p className="shop-muted">Chưa có luật nào chạy.</p>}
        <ul className="shop-list">
          {data.data?.runs.map((run) => (
            <li key={run.id}><span>{run.trigger} · {run.detail}</span><span className="shop-muted">{fmtTime(run.created_at)}</span></li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function ActivityCard({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<{ items: ActivityItem[] }>(`/shops/${shop.id}/activity`), [shop.id]);
  return (
    <Card title="Hoạt động workspace" className="shop-span-3">
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {data.data?.items.length === 0 && <p className="shop-muted">Chưa có hoạt động.</p>}
      <ul className="shop-list">
        {data.data?.items.map((item) => (
          <li key={item.id}>
            <span>
              <strong>{item.title}</strong>
              <div className="shop-muted">{item.detail}</div>
            </span>
            <span className="shop-post-actions">
              <span className="shop-muted">{fmtTime(item.at)}</span>
              <button type="button" className="shop-link" onClick={() => goto(item.tab)}>Mở</button>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function KnowledgeSlice({ shop, mode }: { shop: ShopSummary; mode: "faq" | "policies" }) {
  const loaded = useAsync(() => api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`), [shop.id]);
  const [k, setK] = useState<Knowledge | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { if (loaded.data) setK(loaded.data.knowledge); }, [loaded.data]);
  if (!k) return <p className="shop-muted">{loaded.error ?? "Đang tải…"}</p>;

  const save = async () => {
    setError(null);
    try {
      const out = await api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`, { method: "PUT", json: { knowledge: k } });
      setK(out.knowledge);
      setMsg("Đã lưu.");
    } catch (e) {
      setError(errMsg(e));
    }
  };

  if (mode === "faq") {
    return (
      <Card title="FAQ" actions={<button type="button" className="btn btn-secondary" onClick={() => setK({ ...k, faq: [...k.faq, { q: "", a: "" }] })}>+ Câu hỏi</button>}>
        {error && <Notice kind="error">{error}</Notice>}
        {msg && <Notice kind="ok">{msg}</Notice>}
        {k.faq.map((f, i) => (
          <div key={i} className="shop-faq">
            <input aria-label="Câu hỏi" value={f.q} onChange={(e) => setK({ ...k, faq: k.faq.map((x, j) => j === i ? { ...x, q: e.target.value } : x) })} />
            <textarea aria-label="Trả lời" rows={2} value={f.a} onChange={(e) => setK({ ...k, faq: k.faq.map((x, j) => j === i ? { ...x, a: e.target.value } : x) })} />
            <button type="button" className="shop-x" aria-label="Xóa FAQ" onClick={() => setK({ ...k, faq: k.faq.filter((_, j) => j !== i) })}>✕</button>
          </div>
        ))}
        <button type="button" className="btn btn-primary" onClick={save}>Lưu FAQ</button>
      </Card>
    );
  }

  const fields: [keyof Knowledge, string][] = [
    ["opening_hours", "Giờ mở cửa"],
    ["shipping_policy", "Vận chuyển"],
    ["payment_policy", "Thanh toán"],
    ["return_policy", "Đổi trả"],
    ["buyback_policy", "Thu mua lại"],
    ["consignment_policy", "Ký gửi"],
  ];
  return (
    <Card title="Chính sách">
      {error && <Notice kind="error">{error}</Notice>}
      {msg && <Notice kind="ok">{msg}</Notice>}
      {fields.map(([key, label]) => (
        <Field key={key} label={label}>
          <textarea rows={2} value={String(k[key] ?? "")} onChange={(e) => setK({ ...k, [key]: e.target.value })} />
        </Field>
      ))}
      <button type="button" className="btn btn-primary" onClick={save}>Lưu chính sách</button>
    </Card>
  );
}

function Stat({ label, value }: { label: string; value: string | number | undefined }) {
  return (
    <Card title={label}>
      <div className="shop-stat">{value ?? "—"}</div>
    </Card>
  );
}

function roleLabel(role: string): string {
  if (role === "owner") return "Chủ shop";
  if (role === "manager") return "Quản lý";
  return "Nhân viên";
}

function okStatus(status: string): boolean {
  return status === "connected" || status === "enabled";
}

function digits(value: string): number | null {
  const d = value.replace(/\D/g, "");
  return d ? Number(d) : null;
}

type TaskRow = { id: number; title: string; detail: string; status: string; due_at: string | null; assignee_name: string; assignee_agent_id: number | null };
type MemberRow = { id: number; name: string; email: string; role: string; status: string };
type MembersPayload = { members: MemberRow[]; permissions: Record<string, string[]>; login_note: string };
type PostRow = { id: number; message: string; status: string; scheduled_at: string | null };
type SocialStats = {
  posts: { published: number; scheduled: number };
  comments: { replied: number; needs_human: number; last_30_days: number };
  inbox: { conversations: number; by_channel: { channel: string; count: number }[] };
  pages_connected: number;
};
type Workforce = {
  agents: { key: string; name: string; skills: string[] }[];
  skills: { key: string; name: string; trigger: string }[];
  runs: { id: number; skill_key: string; input_text: string; reply: string; created_at: string }[];
  bot_replies: { id: number; customer_name: string; channel: string; text: string; created_at: string }[];
};
type HealthRow = { key: string; title: string; status: string };
type Health = { channels: HealthRow[]; marketplaces: HealthRow[]; tiktok: HealthRow[]; shipping: HealthRow[]; addons: HealthRow[] };
type AutomationPayload = {
  triggers: { key: string; label: string }[];
  actions?: { key: string; label: string }[];
  conditions?: { key: string; label: string }[];
  automations: { id: number; name: string; trigger_label: string; action_label: string; enabled: boolean; config?: { condition?: string; condition_value?: number } }[];
  runs: { id: number; trigger: string; detail: string; created_at: string }[];
};
type ActivityItem = { id: string; title: string; detail: string; at: string | null; tab: string };

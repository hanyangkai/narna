import { useState } from "react";
import { api, fmtTime, vnd, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Goto = (tab: string) => void;

export function ProjectsPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<{ projects: ProjectRow[] }>(`/shops/${shop.id}/projects`), [shop.id]);
  const [name, setName] = useState("");
  const [detail, setDetail] = useState("");
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/projects`, { method: "POST", json: { name, detail } });
      setName("");
      setDetail("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const setStatus = async (id: number, status: "open" | "done") => {
    await api(`/shops/${shop.id}/projects/${id}`, { method: "PATCH", json: { status } });
    data.reload();
  };

  return (
    <div className="shop-stack">
      <Card title="Dự án mới">
        {error && <Notice kind="error">{error}</Notice>}
        <div className="shop-form-row">
          <input aria-label="Tên dự án" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên dự án" />
          <input aria-label="Mô tả dự án" value={detail} onChange={(e) => setDetail(e.target.value)} placeholder="Mô tả" />
          <button type="button" className="btn btn-primary" disabled={!name.trim()} onClick={create}>Thêm dự án</button>
        </div>
      </Card>
      <Card title="Danh sách dự án">
        {data.data?.projects.length === 0 && <p className="shop-muted">Chưa có dự án.</p>}
        <ul className="shop-list">
          {data.data?.projects.map((project) => (
            <li key={project.id}>
              <span>
                <strong>{project.name}</strong>
                <div className="shop-muted">{project.detail || "Không có mô tả"} · {project.open_tasks} việc mở</div>
              </span>
              <span className="shop-post-actions">
                <Badge tone={project.status === "done" ? "ok" : "warn"}>{project.status === "done" ? "Xong" : "Đang mở"}</Badge>
                <button type="button" className="btn btn-secondary" onClick={() => setStatus(project.id, project.status === "done" ? "open" : "done")}>
                  {project.status === "done" ? "Mở lại" : "Xong"}
                </button>
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function DocumentsPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<{ documents: DocRow[] }>(`/shops/${shop.id}/documents`), [shop.id]);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [kind, setKind] = useState("note");
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/documents`, { method: "POST", json: { title, body, kind } });
      setTitle("");
      setBody("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Tài liệu mới">
        {error && <Notice kind="error">{error}</Notice>}
        <div className="shop-form-row">
          <input aria-label="Tiêu đề tài liệu" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Tiêu đề" />
          <select aria-label="Loại tài liệu" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="note">Ghi chú</option>
            <option value="sop">Quy trình</option>
            <option value="policy">Chính sách nội bộ</option>
            <option value="decision">Quyết định</option>
          </select>
        </div>
        <textarea aria-label="Nội dung tài liệu" rows={4} value={body} onChange={(e) => setBody(e.target.value)} />
        <button type="button" className="btn btn-primary" disabled={!title.trim()} onClick={create}>Lưu tài liệu</button>
      </Card>
      <Card title="Tài liệu đã lưu">
        {data.data?.documents.length === 0 && <p className="shop-muted">Chưa có tài liệu.</p>}
        <ul className="shop-list">
          {data.data?.documents.map((doc) => (
            <li key={doc.id}>
              <span>
                <strong>{doc.title}</strong>
                <div className="shop-muted">{doc.kind} · {fmtTime(doc.updated_at)}</div>
                {doc.body && <div>{doc.body}</div>}
              </span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function StoresPage({ currentId, onSelect, goto }: { currentId: number; onSelect: (id: number) => void; goto: Goto }) {
  const data = useAsync(() => api<{ shops: ShopSummary[] }>("/shops"), []);
  const shops = data.data?.shops ?? [];
  return (
    <Card title="Cửa hàng">
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <ul className="shop-list">
        {shops.map((shop) => (
          <li key={shop.id}>
            <span>
              <strong>{shop.name}</strong>
              <div className="shop-muted">{shop.id === currentId ? "Đang mở" : "Workspace khác"}</div>
            </span>
            <button type="button" className="btn btn-secondary" onClick={() => { onSelect(shop.id); goto("overview"); }}>
              {shop.id === currentId ? "Mở tổng quan" : "Chuyển sang shop này"}
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function InventoryPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<InventoryPayload>(`/shops/${shop.id}/inventory`), [shop.id]);
  const [name, setName] = useState("");
  const [delta, setDelta] = useState("1");
  const [reason, setReason] = useState("Nhập kho");
  const [error, setError] = useState<string | null>(null);

  const adjust = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/inventory/adjust`, { method: "POST", json: { name, delta: Number(delta), reason } });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Điều chỉnh tồn">
        <p className="shop-muted">Mỗi lần đổi tồn ghi vào sổ kho và cập nhật số bot đang dùng.</p>
        {error && <Notice kind="error">{error}</Notice>}
        <div className="shop-form-row">
          <select aria-label="Sản phẩm tồn kho" value={name} onChange={(e) => setName(e.target.value)}>
            <option value="">Chọn sản phẩm</option>
            {data.data?.products.map((p) => <option key={p.name} value={p.name}>{p.name}</option>)}
          </select>
          <input aria-label="Số lượng thay đổi" inputMode="numeric" value={delta} onChange={(e) => setDelta(e.target.value)} />
          <input aria-label="Lý do" value={reason} onChange={(e) => setReason(e.target.value)} />
          <button type="button" className="btn btn-primary" disabled={!name || !Number(delta)} onClick={adjust}>Ghi sổ</button>
        </div>
      </Card>
      <Card title="Tồn hiện tại">
        <ul className="shop-list">
          {data.data?.products.map((p) => (
            <li key={p.name}><span>{p.name}</span><span>{typeof p.stock === "number" ? p.stock : "Chưa theo dõi"}</span></li>
          ))}
        </ul>
      </Card>
      <Card title="Sổ kho">
        {data.data?.moves.length === 0 && <p className="shop-muted">Chưa có lần đổi tồn.</p>}
        <ul className="shop-list">
          {data.data?.moves.map((move) => (
            <li key={move.id}>
              <span>{move.product_name} · {move.delta > 0 ? `+${move.delta}` : move.delta} · còn {move.stock_after ?? "—"}</span>
              <span className="shop-muted">{move.reason} · {fmtTime(move.created_at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function FulfillmentPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<{ items: FulfillRow[] }>(`/shops/${shop.id}/fulfillment`), [shop.id]);
  return (
    <Card title="Đơn cần giao" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("shipping")}>Vận đơn</button>}>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {data.data?.items.length === 0 && <p className="shop-muted">Chưa có đơn.</p>}
      <ul className="shop-list">
        {data.data?.items.map((row) => (
          <li key={row.order_id}>
            <span>
              <strong>Đơn #{row.order_id} · {row.customer_name || "Khách"}</strong>
              <div className="shop-muted">{row.address || "Chưa có địa chỉ"} · {vnd(row.total_amount)}</div>
            </span>
            <span className="shop-post-actions">
              <Badge tone={row.status === "completed" ? "ok" : "warn"}>{row.status}</Badge>
              <span className="shop-muted">{row.tracking_code || row.shipment_status || "Chưa có vận đơn"}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function FinancePage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<FinancePayload>(`/shops/${shop.id}/analytics/finance`), [shop.id]);
  if (data.error) return <Notice kind="error">{data.error}</Notice>;
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  const fin = data.data;
  return (
    <div className="shop-grid">
      <Card title="Doanh thu kỳ này"><div className="shop-stat">{vnd(fin.revenue ?? 0)}</div></Card>
      <Card title="Đã thu"><div className="shop-stat">{vnd(fin.payments.total_received_amount)}</div><p className="shop-muted">{fin.payments.total_received_count} lần thu</p></Card>
      <Card title="Còn phải thu"><div className="shop-stat">{vnd(fin.receivables.total_outstanding)}</div><p className="shop-muted">{fin.receivables.unpaid_orders} chưa thu · {fin.receivables.cod_orders} COD</p></Card>
      <Card title="Theo phương thức" className="shop-span-3">
        {fin.payments.by_method.length === 0 && <p className="shop-muted">Chưa có khoản thu trong kỳ.</p>}
        <ul className="shop-list">
          {fin.payments.by_method.map((row) => (
            <li key={row.method}><span>{row.method}</span><span>{vnd(row.amount)} · {row.count}</span></li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function MemoryPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<MemoryPayload>(`/shops/${shop.id}/memory`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title="Tài liệu">
        {data.data?.documents.length === 0 && <p className="shop-muted">Chưa có tài liệu.</p>}
        <ul className="shop-list">
          {data.data?.documents.map((doc) => (
            <li key={doc.id}><span><strong>{doc.title}</strong><div className="shop-muted">{doc.kind}</div></span></li>
          ))}
        </ul>
      </Card>
      <Card title="Lịch sử quyết định">
        {data.data?.decisions.length === 0 && <p className="shop-muted">Chưa có lịch sử.</p>}
        <ul className="shop-list">
          {data.data?.decisions.map((row) => (
            <li key={row.id}>
              <span><strong>{row.title}</strong><div className="shop-muted">{row.detail}</div></span>
              <span className="shop-muted">{fmtTime(row.at)}</span>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function CustomAgentsPanel({ shop, role }: { shop: ShopSummary; role?: string }) {
  const data = useAsync(() => api<AgentsPayload>(`/shops/${shop.id}/agents`), [shop.id]);
  const [name, setName] = useState("");
  const [skill, setSkill] = useState("consult_close");
  const [instructions, setInstructions] = useState("");
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/agents`, { method: "POST", json: { name, skill_key: skill, instructions, purpose: instructions.slice(0, 120) } });
      setName("");
      setInstructions("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <Card title="Agent do shop tạo">
      <p className="shop-muted">Agent mới chạy kỹ năng đã có của Nana. Hướng dẫn là việc shop giao, không thay bộ kỹ năng.</p>
      {error && <Notice kind="error">{error}</Notice>}
      {role !== "staff" && (
        <>
      <div className="shop-form-row">
        <input aria-label="Tên agent" value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên agent" />
        <select aria-label="Kỹ năng agent" value={skill} onChange={(e) => setSkill(e.target.value)}>
          {data.data?.skills.map((s) => <option key={s.key} value={s.key}>{s.name}</option>)}
        </select>
      </div>
      <textarea aria-label="Hướng dẫn agent" rows={2} value={instructions} onChange={(e) => setInstructions(e.target.value)} placeholder="Việc agent này phụ trách" />
      <button type="button" className="btn btn-primary" disabled={!name.trim()} onClick={create}>Tạo agent</button>
        </>
      )}
      {role === "staff" && <p className="shop-muted">Nhân viên xem agent, không tạo agent mới.</p>}
      <ul className="shop-list">
        {data.data?.agents.map((agent) => (
          <li key={agent.id}>
            <span><strong>{agent.name}</strong><div className="shop-muted">{agent.skill_name} · {agent.instructions || agent.purpose}</div></span>
            <Badge tone={agent.enabled ? "ok" : "warn"}>{agent.enabled ? "Bật" : "Tắt"}</Badge>
          </li>
        ))}
      </ul>
    </Card>
  );
}

export function ApprovalsPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<ApprovalPayload>(`/shops/${shop.id}/approvals`), [shop.id]);
  const [error, setError] = useState<string | null>(null);

  const submit = async (postId: number) => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/approvals`, { method: "POST", json: { post_id: postId } });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const decide = async (id: number, status: "approved" | "rejected") => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/approvals/${id}/decide`, { method: "POST", json: { status } });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Bài nháp">
        <p className="shop-muted">{data.data?.require_post_approval ? "Shop đang bắt buộc duyệt trước khi đăng." : "Duyệt là tùy chọn cho đến khi bật bắt buộc trong Bảo mật."}</p>
        {error && <Notice kind="error">{error}</Notice>}
        <ul className="shop-list">
          {data.data?.drafts.map((post) => (
            <li key={post.id}>
              <span>{post.message || "Bài nháp"}</span>
              <button type="button" className="btn btn-secondary" onClick={() => submit(post.id)}>Gửi duyệt</button>
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Hàng chờ duyệt">
        <ul className="shop-list">
          {data.data?.approvals.map((row) => (
            <li key={row.id}>
              <span><strong>{row.title}</strong><div className="shop-muted">{row.status}</div></span>
              {row.status === "pending" && (
                <span className="shop-post-actions">
                  <button type="button" className="btn btn-primary" onClick={() => decide(row.id, "approved")}>Duyệt</button>
                  <button type="button" className="btn btn-secondary" onClick={() => decide(row.id, "rejected")}>Từ chối</button>
                </span>
              )}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

export function SecurityPage({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<SessionPayload>(`/shops/${shop.id}/session`), [shop.id]);
  const members = useAsync(() => api<{ members: MemberRow[] }>(`/shops/${shop.id}/members`), [shop.id]);
  const [memberId, setMemberId] = useState("");
  const [password, setPassword] = useState("");
  const [issued, setIssued] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const savePassword = async () => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/members/${memberId}/password`, { method: "POST", json: { password } });
      setPassword("");
      members.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const toggleApproval = async () => {
    if (!data.data) return;
    await api(`/shops/${shop.id}/session/settings`, { method: "PUT", json: { require_post_approval: !data.data.require_post_approval } });
    data.reload();
  };

  const issue = async () => {
    setError(null);
    try {
      const out = await api<{ apiKey: string }>(`/shops/${shop.id}/members/${memberId}/access-key`, { method: "POST" });
      setIssued(out.apiKey);
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Phiên hiện tại">
        {data.error && <Notice kind="error">{data.error}</Notice>}
        <p>Vai trò: <strong>{data.data?.role || "—"}</strong></p>
        <p className="shop-muted">{data.data?.email || data.data?.member?.email || "Phiên chủ shop"}</p>
        <button type="button" className="btn btn-secondary" onClick={toggleApproval}>
          {data.data?.require_post_approval ? "Tắt bắt buộc duyệt bài" : "Bắt buộc duyệt bài trước khi đăng"}
        </button>
      </Card>
      <Card title="Mật khẩu thành viên">
        <p className="shop-muted">Thành viên đăng nhập ở màn hình shop bằng email và mật khẩu này. Mã truy cập chỉ hiện một lần.</p>
        {error && <Notice kind="error">{error}</Notice>}
        {issued && <Notice kind="ok">Mã truy cập: {issued}</Notice>}
        <div className="shop-form-row">
          <select aria-label="Thành viên" value={memberId} onChange={(e) => setMemberId(e.target.value)}>
            <option value="">Chọn thành viên</option>
            {members.data?.members.filter((m) => m.role !== "owner").map((m) => (
              <option key={m.id} value={m.id}>{m.name}</option>
            ))}
          </select>
          <input aria-label="Mật khẩu thành viên" type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
          <button type="button" className="btn btn-primary" disabled={!memberId || password.length < 8} onClick={savePassword}>Lưu mật khẩu</button>
          <button type="button" className="btn btn-secondary" disabled={!memberId} onClick={issue}>Cấp mã truy cập</button>
        </div>
      </Card>
    </div>
  );
}

export function NotificationBell({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const data = useAsync(() => api<NotifyPayload>(`/shops/${shop.id}/notifications`), [shop.id]);
  const [open, setOpen] = useState(false);
  const unread = data.data?.unread ?? 0;

  const openItem = async (id: number, tab: string) => {
    await api(`/shops/${shop.id}/notifications/${id}/read`, { method: "POST" });
    data.reload();
    setOpen(false);
    goto(tab);
  };

  return (
    <div className="shop-notify">
      <button type="button" className="btn btn-secondary" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
        Thông báo{unread > 0 ? ` · ${unread}` : ""}
      </button>
      {open && (
        <div className="shop-notify-panel" role="dialog" aria-label="Thông báo">
          {(data.data?.notifications.length ?? 0) === 0 && <p className="shop-muted">Chưa có thông báo.</p>}
          <ul className="shop-list">
            {data.data?.notifications.map((row) => (
              <li key={row.id}>
                <button type="button" className="shop-link" onClick={() => openItem(row.id, row.tab)}>
                  {row.read ? row.title : `● ${row.title}`}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

type ProjectRow = { id: number; name: string; detail: string; status: string; open_tasks: number };
type DocRow = { id: number; title: string; body: string; kind: string; updated_at: string | null };
type InventoryPayload = {
  products: { name: string; stock: number | boolean | null }[];
  moves: { id: number; product_name: string; delta: number; stock_after: number | null; reason: string; created_at: string | null }[];
};
type FulfillRow = { order_id: number; customer_name: string; status: string; total_amount: number; address: string; shipment_status: string; tracking_code: string };
type FinancePayload = {
  revenue: number | null;
  receivables: { unpaid_orders: number; cod_orders: number; total_outstanding: number };
  payments: { total_received_amount: number; total_received_count: number; by_method: { method: string; amount: number; count: number }[] };
};
type MemoryPayload = {
  documents: { id: number; title: string; kind: string }[];
  decisions: { id: string; title: string; detail: string; at: string | null }[];
};
type AgentsPayload = {
  agents: { id: number; name: string; skill_name: string; instructions: string; purpose: string; enabled: boolean }[];
  skills: { key: string; name: string }[];
};
type ApprovalPayload = {
  require_post_approval: boolean;
  drafts: { id: number; message: string }[];
  approvals: { id: number; title: string; status: string }[];
};
type SessionPayload = { role: string; email: string | null; require_post_approval: boolean; member: { email: string } | null };
type MemberRow = { id: number; name: string; role: string };
type NotifyPayload = { unread: number; notifications: { id: number; title: string; tab: string; read: boolean }[] };

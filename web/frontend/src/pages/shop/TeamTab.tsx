import { useEffect, useState } from "react";
import { api, getKey, API_BASE, type ShopSummary } from "./shopApi";
import { DraftApprovals } from "./DraftApprovals";
import { Card, errMsg, Notice, useAsync } from "./ui";

type Lang = "vi" | "en";

export function MembersPane({ lang, canAdmin }: { lang: Lang; canAdmin: boolean }) {
  const data = useAsync(() => api<{ members: { id: number; email: string; role: string; status: string }[] }>("/members"), []);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [role, setRole] = useState("viewer");
  const [error, setError] = useState<string | null>(null);
  const t = lang === "en"
    ? { title: "Team", hint: "Members sign in with their own email. A viewer can read and cannot change shop data.", add: "Add member", email: "Email", password: "Password", role: "Role", disable: "Disable" }
    : { title: "Thành viên", hint: "Mỗi người đăng nhập bằng email riêng. Vai trò xem chỉ đọc, không sửa dữ liệu shop.", add: "Thêm thành viên", email: "Email", password: "Mật khẩu", role: "Vai trò", disable: "Tắt" };

  const add = async () => {
    setError(null);
    try {
      await api("/members", { method: "POST", json: { email, password, role } });
      setEmail("");
      setPassword("");
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <Card title={t.title}>
      <p className="shop-muted">{t.hint}</p>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      <ul className="shop-list">
        {(data.data?.members || []).map((member) => (
          <li key={member.id}>
            <span>{member.email} · {member.role} · {member.status}</span>
            {canAdmin && member.status === "active" && (
              <button type="button" className="shop-link" onClick={async () => {
                await api(`/members/${member.id}`, { method: "DELETE" });
                data.reload();
              }}>{t.disable}</button>
            )}
          </li>
        ))}
      </ul>
      {canAdmin && (
        <>
          <label className="shop-field"><span className="shop-field-label">{t.email}</span><input name="member-email" value={email} onChange={(e) => setEmail(e.target.value)} /></label>
          <label className="shop-field"><span className="shop-field-label">{t.password}</span><input name="member-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} /></label>
          <label className="shop-field"><span className="shop-field-label">{t.role}</span>
            <select value={role} onChange={(e) => setRole(e.target.value)}>
              <option value="viewer">viewer</option>
              <option value="operator">operator</option>
              <option value="admin">admin</option>
            </select>
          </label>
          <button type="button" className="btn btn-primary" onClick={add}>{t.add}</button>
        </>
      )}
    </Card>
  );
}

export function ApprovalsPane({ shop, lang, canAdmin }: { shop: ShopSummary; lang: Lang; canAdmin: boolean }) {
  const data = useAsync(() => api<{ approvals: { id: number; kind: string; status: string; target_type: string; target_id: number; decision_note: string }[] }>(`/shops/${shop.id}/commerce/approvals`), [shop.id]);
  const [error, setError] = useState<string | null>(null);
  const decide = async (id: number, approve: boolean) => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/commerce/approvals/${id}`, { method: "POST", json: { approve, note: "" } });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };
  return (
    <div className="shop-stack">
    <DraftApprovals shop={shop} lang={lang} canAdmin={canAdmin} />
    <Card title={lang === "en" ? "Approval center" : "Trung tâm duyệt"}>
      <p className="shop-muted">{lang === "en" ? "Publish, price, inventory, ads, and refunds stay here until an owner or admin decides." : "Đăng bài, đổi giá, tồn kho, quảng cáo và hoàn tiền nằm đây đến khi chủ shop hoặc admin quyết định."}</p>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      <ul className="shop-list">
        {(data.data?.approvals || []).map((row) => (
          <li key={row.id}>
            <span>{row.kind} · {row.status} · {row.target_type}:{row.target_id}</span>
            {canAdmin && row.status === "pending" && (
              <span>
                <button type="button" className="shop-link" onClick={() => decide(row.id, true)}>{lang === "en" ? "Approve" : "Duyệt"}</button>
                {" · "}
                <button type="button" className="shop-link" onClick={() => decide(row.id, false)}>{lang === "en" ? "Reject" : "Từ chối"}</button>
              </span>
            )}
          </li>
        ))}
      </ul>
      {data.data && data.data.approvals.length === 0 && <p className="shop-muted">{lang === "en" ? "No approvals yet." : "Chưa có việc chờ duyệt."}</p>}
    </Card>
    </div>
  );
}

export function AuditPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<{ audit: { id: number; actor: string; action: string; target: string; created_at: string; detail?: { adqa?: { available?: boolean; dqs?: number; decision?: string; reason?: string } } }[] }>(`/shops/${shop.id}/commerce/approvals`), [shop.id]);
  return (
    <Card title={lang === "en" ? "Audit log" : "Nhật ký"}>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <ul className="shop-list">
        {(data.data?.audit || []).map((row) => {
          const adqa = row.detail?.adqa;
          const score = adqa?.available
            ? `ADQA ${adqa.dqs ?? "—"} · ${adqa.decision || ""}`
            : adqa ? (lang === "en" ? "ADQA unavailable" : "ADQA chưa chấm được") : "";
          return (
            <li key={row.id}><span>{row.action} · {row.target || "—"} · {row.actor}{score ? ` · ${score}` : ""}</span><span className="shop-muted">{row.created_at}</span></li>
          );
        })}
      </ul>
      {data.data && data.data.audit.length === 0 && <p className="shop-muted">{lang === "en" ? "No audit rows yet." : "Chưa có nhật ký."}</p>}
    </Card>
  );
}

type JobRow = { id: number; kind: string; status: string; attempts: number; last_error: string; created_at: string; finished_at: string | null };

export function JobsPane({ shop, lang, canWrite }: { shop: ShopSummary; lang: Lang; canWrite: boolean }) {
  const data = useAsync(() => api<{ jobs: JobRow[] }>(`/shops/${shop.id}/commerce/jobs`), [shop.id]);
  const [connector, setConnector] = useState("shopee");
  const [error, setError] = useState<string | null>(null);
  const pending = (data.data?.jobs || []).some((job) => job.status === "queued" || job.status === "running");
  const reloadJobs = data.reload;
  useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => reloadJobs(), 1000);
    return () => window.clearInterval(timer);
  }, [pending, reloadJobs]);
  const enqueue = async (body: Record<string, string>) => {
    setError(null);
    try {
      await api(`/shops/${shop.id}/commerce/jobs`, { method: "POST", json: body });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };
  return (
    <Card title={lang === "en" ? "Server jobs" : "Việc chạy trên máy chủ"}>
      <p className="shop-muted">{lang === "en" ? "A queued job stays on the server if this window closes." : "Việc đã xếp hàng vẫn chạy trên máy chủ khi đóng cửa sổ này."}</p>
      {error && <Notice kind="error">{error}</Notice>}
      {canWrite && (
        <div className="shop-post-actions">
          <select value={connector} onChange={(e) => setConnector(e.target.value)}>
            <option value="shopee">Shopee</option>
            <option value="lazada">Lazada</option>
            <option value="tiktok_shop">TikTok Shop</option>
            <option value="facebook">Facebook</option>
          </select>
          <button type="button" className="btn btn-secondary" onClick={() => enqueue({ kind: "sync", connector, resource: "all" })}>{lang === "en" ? "Queue sync" : "Xếp hàng đồng bộ"}</button>
          <button type="button" className="btn btn-secondary" onClick={() => enqueue({ kind: "north_star", brief: lang === "en" ? "30 day review" : "Rà soát 30 ngày" })}>{lang === "en" ? "Queue business review" : "Xếp hàng rà soát"}</button>
        </div>
      )}
      <ul className="shop-list">
        {(data.data?.jobs || []).map((job) => (
          <li key={job.id}>
            <span>{job.kind} · {job.status} · {lang === "en" ? "attempt" : "lần"} {job.attempts}</span>
            <span className="shop-muted">{job.last_error || job.finished_at || job.created_at}</span>
          </li>
        ))}
      </ul>
    </Card>
  );
}

async function downloadAuthed(path: string, filename: string) {
  const res = await fetch(`${API_BASE}${path}`, { headers: { Authorization: `Bearer ${getKey()}` } });
  if (!res.ok) throw new Error(await res.text());
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

export function DataPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<{
    shop: { name: string; currency: string; timezone: string; language: string };
    counts: { orders: number; canonical: number; jobs: number };
    downloads: { orders_csv: string; customers_csv: string; orders_crm_csv: string };
    secrets_included: boolean;
  }>(`/shops/${shop.id}/commerce/export`), [shop.id]);
  const [error, setError] = useState<string | null>(null);
  const save = async (path: string, filename: string) => {
    setError(null);
    try {
      await downloadAuthed(path, filename);
    } catch (e) {
      setError(errMsg(e));
    }
  };
  return (
    <Card title={lang === "en" ? "Data controls" : "Kiểm soát dữ liệu"}>
      <p className="shop-muted">{lang === "en" ? "Exports include shop records. Channel tokens and passwords are not included. Customer deletion stays on the customer page." : "Bản xuất gồm dữ liệu shop. Token kênh và mật khẩu không nằm trong bản xuất. Xóa khách vẫn làm trên trang khách hàng."}</p>
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {error && <Notice kind="error">{error}</Notice>}
      {data.data && (
        <>
          <p>{data.data.shop.name} · {data.data.shop.language} · {data.data.shop.currency} · {data.data.shop.timezone}</p>
          <p className="shop-muted">{lang === "en" ? "Orders" : "Đơn"} {data.data.counts.orders} · {lang === "en" ? "Shared records" : "Hồ sơ chung"} {data.data.counts.canonical} · {lang === "en" ? "Jobs" : "Việc"} {data.data.counts.jobs}</p>
          <div className="shop-post-actions">
            <button type="button" className="btn btn-secondary" onClick={() => save(data.data!.downloads.orders_csv, `orders-${shop.id}.csv`)}>{lang === "en" ? "Download orders" : "Tải đơn hàng"}</button>
            <button type="button" className="btn btn-secondary" onClick={() => save(data.data!.downloads.customers_csv, `customers-${shop.id}.csv`)}>{lang === "en" ? "Download customers" : "Tải khách hàng"}</button>
          </div>
        </>
      )}
    </Card>
  );
}

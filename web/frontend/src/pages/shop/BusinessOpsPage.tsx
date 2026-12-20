import { api, fmtTime, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";
import { useState } from "react";

type Reminder = {
  id: number;
  customer_id: number;
  customer_name: string;
  text: string;
  due_at: string;
  overdue: boolean;
};

export default function BusinessOpsPage({ shop, goto }: { shop: ShopSummary; goto: (tab: string) => void }) {
  const reminders = useAsync(
    () => api<{ reminders: Reminder[] }>(`/shops/${shop.id}/crm/reminders?status=open`),
    [shop.id],
  );
  const [busy, setBusy] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const markDone = async (id: number) => {
    setBusy(id);
    setError(null);
    try {
      await api(`/shops/${shop.id}/crm/reminders/${id}`, { method: "PATCH", json: { done: true } });
      reminders.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Nhắc việc khách hàng">
        <p className="shop-muted">Follow-up đang mở từ CRM. Đây là việc vận hành đã có dữ liệu thật.</p>
        {error && <Notice kind="error">{error}</Notice>}
        {reminders.error && <Notice kind="error">{reminders.error}</Notice>}
        {reminders.loading && !reminders.data && <p className="shop-muted">Đang tải…</p>}
        {reminders.data?.reminders.length === 0 && <p className="shop-muted">Không có nhắc việc đang mở.</p>}
        <ul className="shop-list">
          {reminders.data?.reminders.map((r) => (
            <li key={r.id}>
              <span>
                <strong>{r.customer_name || `Khách #${r.customer_id}`}</strong>
                <div className="shop-muted">{r.text}</div>
                <div className="shop-muted">{fmtTime(r.due_at)}</div>
              </span>
              <span className="shop-post-actions">
                {r.overdue && <Badge tone="bad">Quá hạn</Badge>}
                <button type="button" className="btn btn-secondary" disabled={busy === r.id} onClick={() => markDone(r.id)}>
                  Xong
                </button>
              </span>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Lối tắt vận hành">
        <div className="shop-post-actions">
          <button type="button" className="btn btn-secondary" onClick={() => goto("customers")}>Khách hàng</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("orders")}>Đơn hàng</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("inbox")}>Hộp thư</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("knowledge")}>Kiến thức shop</button>
        </div>
      </Card>

      <Card title="Việc nội bộ và đội ngũ">
        <p className="shop-muted">Việc nội bộ và thành viên được quản lý trên các trang riêng của phân hệ Kinh doanh.</p>
        <div className="shop-post-actions">
          <button type="button" className="btn btn-secondary" onClick={() => goto("tasks")}>Công việc</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("team")}>Đội ngũ</button>
        </div>
      </Card>
    </div>
  );
}

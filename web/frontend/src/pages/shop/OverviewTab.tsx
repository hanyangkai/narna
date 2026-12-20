import { api, type Overview } from "./shopApi";
import { Badge, Card, useAsync } from "./ui";

type Service = {
  key: string;
  title: string;
  description: string;
  status: "available" | "planned";
  enabled: boolean;
  connected: boolean;
  plan_allowed: boolean;
  mode: string | null;
};

export default function OverviewTab({ overview, goto }: { overview: Overview; goto: (tab: string) => void }) {
  const caps = useAsync(() => api<{ services: Service[] }>(`/shops/${overview.shop.id}/facebook/capabilities`), [overview.shop.id]);
  const q = overview.quota;
  const tone = q.percent >= 100 ? "bad" : q.percent >= 80 ? "warn" : "ok";
  const page = overview.pages.find((p) => p.status === "connected");

  return (
    <div className="shop-stack">
    <div className="shop-overview-kpis">
      <Card title="Tin nhắn AI tháng này">
        <div className="shop-quota-nums">
          <strong>{q.used.toLocaleString("vi-VN")}</strong> / {q.limit.toLocaleString("vi-VN")} tin
          <Badge tone={tone}>{q.percent}%</Badge>
        </div>
        <div className="shop-bar" role="progressbar" aria-valuenow={Math.min(q.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
          <div className={`shop-bar-fill shop-bar-${tone}`} style={{ width: `${Math.min(q.percent, 100)}%` }} />
        </div>
        <p className="shop-muted">
          Còn {q.remaining.toLocaleString("vi-VN")} tin · Gói {overview.plan.name}.{" "}
          {q.exhausted ? "Bot đã dừng trả lời tự động — " : q.percent >= 80 ? "Sắp hết hạn mức — " : ""}
          <button type="button" className="shop-link" onClick={() => goto("billing")}>
            Nâng cấp gói
          </button>
        </p>
      </Card>

      <Card title="Đơn hôm nay">
        <div className="shop-stat">{overview.today_orders}</div>
        <p className="shop-muted">{overview.new_orders} đơn mới chờ xác nhận</p>
        <button type="button" className="shop-link" onClick={() => goto("orders")}>
          Xem đơn hàng →
        </button>
      </Card>

      <Card title="Cần người xử lý">
        <div className={`shop-stat ${overview.needs_human ? "shop-stat-alert" : ""}`}>{overview.needs_human}</div>
        <p className="shop-muted">Hội thoại bot đã tạm dừng và chuyển cho bạn</p>
        <button type="button" className="shop-link" onClick={() => goto("content")}>
          Mở hộp thư →
        </button>
      </Card>
    </div>
    <div className="shop-grid">

      <Card title="Kết nối Facebook" className="shop-span-3">
        <ul className="shop-list">
          <li>
            <span>Page</span>
            {page ? (
              <span>
                {page.name || page.page_id} <Badge tone="ok">Đã kết nối</Badge>
              </span>
            ) : (
              <span>
                <Badge tone="warn">Chưa kết nối</Badge>{" "}
                <button type="button" className="shop-link" onClick={() => goto("content")}>
                  Kết nối Page
                </button>
              </span>
            )}
          </li>
          <li>
            <span>Tài khoản quảng cáo</span>
            {overview.ad_account ? (
              <span>
                {overview.ad_account.name || overview.ad_account.ad_account_id} <Badge tone="ok">Đã kết nối</Badge>
              </span>
            ) : (
              <span>
                <Badge tone="muted">Chưa kết nối</Badge>{" "}
                <button type="button" className="shop-link" onClick={() => goto("ads")}>
                  Kết nối
                </button>
              </span>
            )}
          </li>
          <li>
            <span>Chế độ hệ thống</span>
            <Badge tone={overview.mode === "live" ? "ok" : "info"}>{overview.mode === "live" ? "Hoạt động thật" : "Thử nghiệm (mock)"}</Badge>
          </li>
        </ul>
      </Card>

      <Card title="Dịch vụ Facebook" className="shop-span-3">
        {caps.loading && <p className="shop-muted">Đang tải…</p>}
        <div className="shop-services">
          {caps.data?.services.map((s) => (
            <div key={s.key} className={`shop-service ${s.status === "planned" ? "shop-service-planned" : ""}`}>
              <div className="shop-service-top">
                <strong>{s.title}</strong>
                {s.status === "planned" ? (
                  <Badge tone="muted">Sắp ra mắt</Badge>
                ) : s.enabled ? (
                  <Badge tone="ok">Đang bật</Badge>
                ) : !s.plan_allowed ? (
                  <Badge tone="warn">Cần gói Pro</Badge>
                ) : (
                  <Badge tone="info">Chưa kết nối</Badge>
                )}
              </div>
              <p>{s.description}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
    </div>
  );
}

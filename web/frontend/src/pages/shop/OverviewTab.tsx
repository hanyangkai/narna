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

export default function OverviewTab({ overview, goto, lang = "en" }: { overview: Overview; goto: (tab: string) => void; lang?: "vi" | "en" }) {
  const caps = useAsync(() => api<{ services: Service[] }>(`/shops/${overview.shop.id}/facebook/capabilities`), [overview.shop.id]);
  const q = overview.quota;
  const tone = q.percent >= 100 ? "bad" : q.percent >= 80 ? "warn" : "ok";
  const page = overview.pages.find((p) => p.status === "connected");
  const en = lang === "en";
  const n = (value: number) => value.toLocaleString(en ? "en-US" : "vi-VN");

  return (
    <>
    <div className="shop-grid">
      <Card title={en ? "AI messages this month" : "Tin nhắn AI tháng này"} className="shop-span-2">
        <div className="shop-quota-nums">
          <strong>{n(q.used)}</strong> / {n(q.limit)} {en ? "messages" : "tin"}
          <Badge tone={tone}>{q.percent}%</Badge>
        </div>
        <div className="shop-bar" role="progressbar" aria-valuenow={Math.min(q.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
          <div className={`shop-bar-fill shop-bar-${tone}`} style={{ width: `${Math.min(q.percent, 100)}%` }} />
        </div>
        <p className="shop-muted">
          {en ? `${n(q.remaining)} left (${n(q.free_remaining ?? q.remaining)} free this month, ${n(q.credits ?? 0)} prepaid). ` : `Còn ${n(q.remaining)} tin (${n(q.free_remaining ?? q.remaining)} tin tặng của tháng, ${n(q.credits ?? 0)} tin đã nạp). `}
          {q.exhausted ? (en ? "The bot stopped automatic replies — " : "Bot đã dừng trả lời tự động — ") : q.percent >= 80 ? (en ? "Almost used up — " : "Sắp hết tin nhắn — ") : ""}
          <button type="button" className="shop-link" onClick={() => goto("billing")}>
            {en ? "Top up" : "Nạp tin nhắn"}
          </button>
        </p>
      </Card>

      <Card title={en ? "Orders today" : "Đơn hôm nay"}>
        <div className="shop-stat">{overview.today_orders}</div>
        <p className="shop-muted">{en ? `${overview.new_orders} new orders waiting` : `${overview.new_orders} đơn mới chờ xác nhận`}</p>
        <button type="button" className="shop-link" onClick={() => goto("orders")}>
          {en ? "View orders →" : "Xem đơn hàng →"}
        </button>
      </Card>

      <Card title={en ? "Needs a person" : "Cần người xử lý"}>
        <div className={`shop-stat ${overview.needs_human ? "shop-stat-alert" : ""}`}>{overview.needs_human}</div>
        <p className="shop-muted">{en ? "Conversations the bot paused and handed to you" : "Hội thoại bot đã tạm dừng và chuyển cho bạn"}</p>
        <button type="button" className="shop-link" onClick={() => goto("content")}>
          {en ? "Open inbox →" : "Mở hộp thư →"}
        </button>
      </Card>
    </div>
    <div className="shop-grid">

      <Card title={en ? "Facebook connection" : "Kết nối Facebook"} className="shop-span-2">
        <ul className="shop-list">
          <li>
            <span>Page</span>
            {page ? (
              <span>
                {page.name || page.page_id} <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge>
              </span>
            ) : (
              <span>
                <Badge tone="warn">{en ? "Not connected" : "Chưa kết nối"}</Badge>{" "}
                <button type="button" className="shop-link" onClick={() => goto("content")}>
                  {en ? "Connect Page" : "Kết nối Page"}
                </button>
              </span>
            )}
          </li>
          <li>
            <span>{en ? "Ad account" : "Tài khoản quảng cáo"}</span>
            {overview.ad_account ? (
              <span>
                {overview.ad_account.name || overview.ad_account.ad_account_id} <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge>
              </span>
            ) : (
              <span>
                <Badge tone="muted">{en ? "Not connected" : "Chưa kết nối"}</Badge>{" "}
                <button type="button" className="shop-link" onClick={() => goto("ads")}>
                  {en ? "Connect" : "Kết nối"}
                </button>
              </span>
            )}
          </li>
          <li>
            <span>{en ? "System mode" : "Chế độ hệ thống"}</span>
            <Badge tone={overview.mode === "live" ? "ok" : "info"}>{overview.mode === "live" ? (en ? "Live" : "Hoạt động thật") : (en ? "Mock" : "Thử nghiệm (mock)")}</Badge>
          </li>
        </ul>
      </Card>

      <Card title={en ? "Facebook services" : "Dịch vụ Facebook"} className="shop-span-3">
        {caps.loading && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
        <div className="shop-services">
          {caps.data?.services.map((s) => (
            <div key={s.key} className={`shop-service ${s.status === "planned" ? "shop-service-planned" : ""}`}>
              <div className="shop-service-top">
                <strong>{s.title}</strong>
                {s.status === "planned" ? (
                  <Badge tone="muted">{en ? "Coming soon" : "Sắp ra mắt"}</Badge>
                ) : s.enabled ? (
                  <Badge tone="ok">{en ? "On" : "Đang bật"}</Badge>
                ) : !s.plan_allowed ? (
                  <Badge tone="warn">{en ? "Opens after a top-up" : "Mở khi nạp lần đầu"}</Badge>
                ) : (
                  <Badge tone="info">{en ? "Not connected" : "Chưa kết nối"}</Badge>
                )}
              </div>
              <p>{s.description}</p>
            </div>
          ))}
        </div>
      </Card>
    </div>
    </>
  );
}

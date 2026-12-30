import { api, fmtTime, hasQuotaWindow, usageTone, type Overview, type QuotaWindow } from "./shopApi";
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

function UsageBar({ label, window, lang }: { label: string; window: QuotaWindow; lang: "vi" | "en" }) {
  const tone = usageTone(window.percent);
  const pct = Math.min(window.percent, 100);
  return (
    <div>
      <div className="shop-quota-nums">
        <span>{label}</span>
        <Badge tone={tone}>{Math.round(window.percent)}%</Badge>
      </div>
      <div className="shop-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={label}>
        <div className={`shop-bar-fill shop-bar-${tone}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export default function OverviewTab({ overview, goto, lang = "en" }: { overview: Overview; goto: (tab: string) => void; lang?: "vi" | "en" }) {
  const caps = useAsync(() => api<{ services: Service[] }>(`/shops/${overview.shop.id}/facebook/capabilities`), [overview.shop.id]);
  const q = overview.quota;
  const page = overview.pages.find((p) => p.status === "connected");
  const en = lang === "en";
  const session = hasQuotaWindow(q.session) ? q.session : null;
  const week = hasQuotaWindow(q.week) ? q.week : null;
  const sessionLabel = session
    ? (en
      ? `Current session: ${Math.round(session.percent)}% — resets at ${fmtTime(session.reset_at, lang)}`
      : `Phiên hiện tại: ${Math.round(session.percent)}% — làm mới lúc ${fmtTime(session.reset_at, lang)}`)
    : "";
  const weekLabel = week
    ? (en
      ? `This week: ${Math.round(week.percent)}% — resets ${fmtTime(week.reset_at, lang)}`
      : `Tuần này: ${Math.round(week.percent)}% — làm mới ${fmtTime(week.reset_at, lang)}`)
    : "";

  return (
    <>
    <div className="shop-grid">
      <Card title={en ? "AI usage" : "Hạn mức AI"} className="shop-span-2">
        <p>
          <Badge tone="info">{overview.plan.name}</Badge>
          {overview.shop.is_trial ? <>{" "}<Badge tone="warn">{en ? "Trial" : "Dùng thử"}</Badge></> : null}
          {(q.renewal_at || overview.shop.plan_expires_at)
            ? (en ? ` · renews ${fmtTime(q.renewal_at || overview.shop.plan_expires_at, lang)}` : ` · gia hạn ${fmtTime(q.renewal_at || overview.shop.plan_expires_at, lang)}`)
            : ""}
        </p>
        {session && week ? (
          <>
            <UsageBar label={sessionLabel} window={session} lang={lang} />
            <UsageBar label={weekLabel} window={week} lang={lang} />
          </>
        ) : (
          <p className="shop-muted">{en ? `Usage ${Math.round(q.percent)}%` : `Hạn mức ${Math.round(q.percent)}%`}</p>
        )}
        <p className="shop-muted">
          {q.exhausted ? (en ? "The bot paused automatic replies — " : "Bot đã tạm dừng trả lời tự động — ") : q.percent >= 80 ? (en ? "Usage is getting high — " : "Hạn mức sắp đầy — ") : ""}
          <button type="button" className="shop-link" onClick={() => goto("billing")}>
            {en ? "Upgrade" : "Nâng cấp"}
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
                  <Badge tone="warn">{en ? "Opens with Pro" : "Mở với gói Pro"}</Badge>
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

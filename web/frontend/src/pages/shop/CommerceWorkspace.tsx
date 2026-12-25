import { useMemo, useState } from "react";
import { api, fmtTime, formatMoney, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

export const COMMERCE_TABS: [string, string, string][] = [
  ["sc-overview", "Tổng quan bán hàng", "🏠"],
  ["sc-command", "Ra lệnh cho Nana", "⌨️"],
  ["sc-accounts", "Tài khoản MXH", "👤"],
  ["sc-studio", "Xưởng nội dung", "✍️"],
  ["sc-calendar", "Lịch nội dung", "📅"],
  ["sc-inbox", "Hộp thư chung", "📥"],
  ["sc-listening", "Lắng nghe MXH", "👂"],
  ["sc-campaigns", "Chiến dịch", "🎯"],
  ["sc-stores", "Cửa hàng", "🏪"],
  ["sc-products", "Sản phẩm", "🏷️"],
  ["sc-orders", "Đơn đa kênh", "📦"],
  ["sc-inventory", "Tồn kho", "📉"],
  ["sc-customers", "Khách đa kênh", "🪪"],
  ["sc-analytics", "Lợi nhuận", "💹"],
  ["sc-agents", "Đội AI", "🤖"],
  ["sc-integrations", "Tích hợp", "🔌"],
];

type Lang = "vi" | "en";
type Props = { shop: ShopSummary; tab: string; goto: (tab: string) => void; lang?: Lang };

function t(lang: Lang, vi: string, en: string) {
  return lang === "en" ? en : vi;
}

function money(shop: ShopSummary, lang: Lang, value: number | null | undefined) {
  return formatMoney(value, shop.currency || "VND", lang);
}

const CAP_LABEL: Record<string, [string, string]> = {
  inbound_messages: ["Nhận tin nhắn", "Receive messages"],
  reply_messages: ["Trả lời tin nhắn", "Reply to messages"],
  inbound_comments: ["Đọc bình luận", "Read comments"],
  reply_comments: ["Trả lời bình luận", "Reply to comments"],
  private_reply: ["Trả lời riêng", "Private reply"],
  publish_post: ["Đăng bài", "Publish posts"],
  schedule_post: ["Hẹn giờ đăng", "Schedule posts"],
  insights: ["Thống kê", "Insights"],
  poll_replies: ["Đọc trả lời", "Read replies"],
  orders: ["Đơn hàng", "Orders"],
  products: ["Sản phẩm", "Products"],
  reviews: ["Đánh giá", "Reviews"],
  chat: ["Chat", "Chat"],
  video: ["Video", "Video"],
  webhooks: ["Webhook", "Webhooks"],
  inventory: ["Tồn kho", "Inventory"],
  send_outside_24h: ["Nhắn ngoài 24 giờ", "Message outside 24 hours"],
  direct_messages: ["Tin nhắn trực tiếp", "Direct messages"],
  personal_zalo: ["Zalo cá nhân", "Personal Zalo"],
};

const CAP_STATUS: Record<string, [string, string]> = {
  available: ["làm được", "available"],
  flagged: ["cần bật thêm", "needs an extra flag"],
  permission_dependent: ["cần nền tảng duyệt", "needs platform approval"],
  deferred: ["chưa làm", "not built yet"],
  pending: ["chờ kết nối", "waiting for connection"],
  not_possible: ["nền tảng không cho", "platform does not allow this"],
  unsupported: ["không hỗ trợ", "unsupported"],
  prepare_only: ["chỉ soạn nháp", "draft only"],
};

const MISSING_LABEL: Record<string, [string, string]> = {
  product_cost: ["giá vốn", "product cost"],
  ad_spend: ["chi phí quảng cáo", "ad spend"],
  fulfillment_cost: ["phí giao hàng", "fulfillment cost"],
  payment_fees: ["phí thanh toán", "payment fees"],
};

const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "muted"> = {
  connected: "ok",
  pending: "warn",
  needs_reauth: "warn",
  not_connected: "muted",
  unavailable: "bad",
  error: "bad",
};

function statusLabel(s: string, lang: Lang) {
  const labels: Record<string, [string, string]> = {
    connected: ["Đã kết nối", "Connected"],
    pending: ["Chờ kết nối chính thức", "Waiting for official connection"],
    needs_reauth: ["Cần ủy quyền lại", "Needs reauthorization"],
    not_connected: ["Chưa kết nối", "Not connected"],
    unavailable: ["Không khả dụng", "Unavailable"],
  };
  const pair = labels[s];
  return pair ? t(lang, pair[0], pair[1]) : s;
}

function pair(map: Record<string, [string, string]>, key: string, lang: Lang) {
  const found = map[key];
  return found ? t(lang, found[0], found[1]) : key;
}

export default function CommerceWorkspace({ shop, tab, goto, lang = "en" }: Props) {
  if (tab === "sc-command") return <CommandPane shop={shop} lang={lang} />;
  if (tab === "sc-accounts" || tab === "sc-integrations" || tab === "sc-stores") {
    return <ConnectorsPane shop={shop} mode={tab} lang={lang} />;
  }
  if (tab === "sc-studio") return <StudioPane shop={shop} lang={lang} />;
  if (tab === "sc-calendar") return <CalendarPane shop={shop} lang={lang} />;
  if (tab === "sc-inbox") return <InboxPane shop={shop} lang={lang} />;
  if (tab === "sc-listening") return <ListeningPane shop={shop} lang={lang} />;
  if (tab === "sc-campaigns") return <CampaignsPane shop={shop} lang={lang} />;
  if (tab === "sc-products") return <ProductsPane shop={shop} lang={lang} goto={goto} />;
  if (tab === "sc-orders") return <OrdersPane shop={shop} lang={lang} />;
  if (tab === "sc-inventory") return <InventoryPane shop={shop} lang={lang} />;
  if (tab === "sc-customers") return <CustomersPane shop={shop} lang={lang} />;
  if (tab === "sc-analytics") return <AnalyticsPane shop={shop} lang={lang} />;
  if (tab === "sc-agents") return <AgentsPane shop={shop} lang={lang} />;
  return <OverviewPane shop={shop} goto={goto} lang={lang} />;
}

function OverviewPane({ shop, goto, lang }: { shop: ShopSummary; goto: (t: string) => void; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/overview?lang=${lang}`), [shop.id, lang]);
  if (data.error) return <Notice kind="error">{data.error}</Notice>;
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  const d = data.data;
  return (
    <div className="shop-stack">
      <Card title={t(lang, `Xin chào ${shop.name}`, `Hello ${shop.name}`)}>
        <p>{t(lang, "Một chỗ để xem kênh đã nối, đơn hàng, tin chờ trả lời và việc cần bạn duyệt. Không cần biết API.", "One place for connected channels, orders, unanswered messages, and items waiting for your approval.")}</p>
        <div className="shop-kpis">
          <div><span>{t(lang, "Doanh thu (7 ngày)", "Revenue (7 days)")}</span><strong>{money(shop, lang, d.sales?.revenue)}</strong></div>
          <div><span>{t(lang, "Đơn", "Orders")}</span><strong>{d.sales?.orders ?? "—"}</strong></div>
          <div><span>{t(lang, "Tin chờ trả lời", "Unanswered")}</span><strong>{d.unanswered_messages ?? 0}</strong></div>
          <div><span>{t(lang, "Việc chờ duyệt", "Waiting for approval")}</span><strong>{d.pending_approvals?.length ?? 0}</strong></div>
        </div>
        {d.sales?.gross_profit == null && (
          <p className="shop-muted">{t(lang, "Chưa tính được lợi nhuận gộp vì thiếu giá vốn hoặc chi phí khác. Nana không bịa số.", "Gross profit stays blank until product cost or other costs are present. Nana does not invent the number.")}</p>
        )}
      </Card>
      <div className="shop-grid">
        <Card title={t(lang, "Kênh đã kết nối", "Connected channels")} className="shop-span-2">
          {d.connected_channels?.length ? (
            <ul className="shop-list">
              {d.connected_channels.map((c: any) => (
                <li key={c.key}><span>{c.title}</span><Badge tone="ok">{statusLabel(c.status, lang)}</Badge></li>
              ))}
            </ul>
          ) : (
            <p className="shop-muted">{t(lang, "Chưa nối kênh nào. Mở «Tích hợp» để xem kênh nào sẵn sàng.", "No channel is connected yet. Open Integrations to see which channels are ready.")}</p>
          )}
          <button type="button" className="shop-link" onClick={() => goto("sc-integrations")}>{t(lang, "Xem tất cả tích hợp", "See all integrations")}</button>
        </Card>
        <Card title={t(lang, "Nana đề xuất", "Nana suggests")}>
          <ul className="shop-list">
            {(d.recommendations || []).map((r: any, i: number) => (
              <li key={i}><span>{r.text}</span></li>
            ))}
          </ul>
        </Card>
        <Card title={t(lang, "Đơn gần đây", "Recent orders")} className="shop-span-2">
          <ul className="shop-list">
            {(d.recent_orders || []).slice(0, 6).map((o: any) => (
              <li key={o.id}><span>#{o.id} · {o.customer_name || t(lang, "Khách", "Customer")} · {o.platform || o.source}</span><strong>{money(shop, lang, o.total_amount)}</strong></li>
            ))}
            {!d.recent_orders?.length && <li className="shop-muted">{t(lang, "Chưa có đơn.", "No orders yet.")}</li>}
          </ul>
        </Card>
        <Card title={t(lang, "Lịch nội dung", "Content calendar")}>
          <ul className="shop-list">
            {(d.calendar || []).slice(0, 5).map((c: any) => (
              <li key={c.id}><span>{c.title}</span><Badge tone="muted">{c.status}</Badge></li>
            ))}
          </ul>
          <button type="button" className="shop-link" onClick={() => goto("sc-calendar")}>{t(lang, "Mở lịch", "Open calendar")}</button>
        </Card>
      </div>
    </div>
  );
}

function CommandResult({ data, intent, lang, currency }: { data: any; intent: string; lang: Lang; currency: string }) {
  if (!data) return null;
  if (intent === "unanswered") {
    return (
      <div>
        <p>{t(lang, "Có", "There are")} <strong>{data.unanswered ?? 0}</strong> {t(lang, "hội thoại đang chờ.", "conversations waiting.")}</p>
        <ul className="shop-list">
          {(data.conversations || []).slice(0, 8).map((c: any) => (
            <li key={c.id}><span>{c.customer}: {c.preview}</span></li>
          ))}
        </ul>
        {(data.limitations || []).map((l: string) => <p key={l} className="shop-muted">{l}</p>)}
      </div>
    );
  }
  if (data.kpis) {
    return (
      <div className="shop-kpis">
        <div><span>{t(lang, "Doanh thu", "Revenue")}</span><strong>{formatMoney(data.kpis.revenue, currency, lang)}</strong></div>
        <div><span>{t(lang, "Đơn", "Orders")}</span><strong>{data.kpis.orders}</strong></div>
        <div><span>{t(lang, "Lợi nhuận gộp", "Gross profit")}</span><strong>{data.kpis.gross_profit == null ? t(lang, "Chưa đủ dữ liệu", "Not enough data") : formatMoney(data.kpis.gross_profit, currency, lang)}</strong></div>
      </div>
    );
  }
  if (data.answer) return <p>{data.answer}</p>;
  if (data.title && data.variants) {
    return <p>{t(lang, `Đã soạn nháp «${data.title}» cho ${(data.platforms || []).join(", ")}. Chưa đăng.`, `Drafted “${data.title}” for ${(data.platforms || []).join(", ")}. Nothing was published.`)}</p>;
  }
  if (data.content) return <p>{t(lang, "Nháp đã gửi duyệt. Chưa đăng lên kênh nào.", "The draft was sent for approval. Nothing was published.")}</p>;
  return <p className="shop-muted">{t(lang, "Nana đã làm xong phần được phép. Mở đúng mục bên trái để xem chi tiết.", "Nana finished the allowed part. Open the matching section for details.")}</p>;
}

function CommandPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const [text, setText] = useState(t(lang, "Tìm tin nhắn khách chưa trả lời", "Find unanswered customer messages"));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);
  const run = async () => {
    setBusy(true); setError(null);
    try {
      setResult(await api(`/shops/${shop.id}/commerce/command`, { method: "POST", json: { text } }));
    } catch (e) { setError(errMsg(e)); }
    finally { setBusy(false); }
  };
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Ra lệnh bằng lời thường", "Give a plain-language command")}>
        <p className="shop-muted">{t(lang, "Ví dụ: «Hiệu suất cửa hàng tuần này», «Soạn lịch TikTok 30 ngày», «Tìm tin chưa trả lời».", "Examples: “Store performance this week”, “Draft a 30-day TikTok calendar”, “Find unanswered messages”.")}</p>
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy || !text.trim()} onClick={run}>{busy ? t(lang, "Đang làm…", "Working…") : t(lang, "Làm giúp tôi", "Do this")}</button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
      </Card>
      {result && (
        <Card title={`${t(lang, "Kết quả", "Result")} · ${result.intent}`}>
          {result.approval_required && <Notice kind="info">{t(lang, "Việc này cần bạn duyệt trước khi đăng, gửi hoặc đổi giá.", "This needs your approval before anything is published, sent, or repriced.")}</Notice>}
          <p className="shop-muted">{t(lang, "Nana dùng dữ liệu shop thật. Kênh chưa nối sẽ hiện là chờ, không giả vờ thành công.", "Nana uses real shop data. A channel that is not connected stays pending.")}</p>
          <CommandResult data={result.deliverable} intent={result.intent} lang={lang} currency={shop.currency || "VND"} />
        </Card>
      )}
    </div>
  );
}

function ConnectorsPane({ shop, mode, lang }: { shop: ShopSummary; mode: string; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/connectors`), [shop.id]);
  const health = useAsync(() => api<any>(`/shops/${shop.id}/commerce/health`), [shop.id]);
  const [syncing, setSyncing] = useState<string | null>(null);
  const [syncNote, setSyncNote] = useState<string | null>(null);
  const items = useMemo(() => {
    const all = data.data?.connectors || [];
    if (mode === "sc-accounts") return all.filter((c: any) => c.category === "social");
    if (mode === "sc-stores") return all.filter((c: any) => c.category === "commerce");
    return all;
  }, [data.data, mode]);
  const sync = async (key: string) => {
    setSyncing(key); setSyncNote(null);
    try {
      const out = await api<any>(`/shops/${shop.id}/commerce/connectors/${key}/sync`, { method: "POST", json: {} });
      const pulled = out.result?.pulled;
      setSyncNote(pulled
        ? t(lang, `${key}: đã kéo dữ liệu từ API chính thức.`, `${key}: pulled data from the official API.`)
        : t(lang, `${key}: lần gọi này không kéo dữ liệu mới.`, `${key}: this call did not pull new data.`));
      data.reload();
      health.reload();
    } catch (e) { setSyncNote(errMsg(e)); }
    finally { setSyncing(null); }
  };
  if (data.error) return <Notice kind="error">{data.error}</Notice>;
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  const title = mode === "sc-accounts"
    ? t(lang, "Tài khoản mạng xã hội", "Social accounts")
    : mode === "sc-stores" ? t(lang, "Cửa hàng và sàn", "Stores and marketplaces") : t(lang, "Tích hợp", "Integrations");
  return (
    <div className="shop-stack">
      <Card title={title}>
        <p className="shop-muted">{t(lang, "Mỗi kênh hiện đúng việc làm được. Kênh chưa có quyền đối tác sẽ ghi «chờ», không báo kết nối giả.", "Each channel shows only what it can do. A channel without partner access stays pending.")}</p>
        {syncNote && <Notice kind="info">{syncNote}</Notice>}
      </Card>
      <div className="shop-services">
        {items.map((c: any) => (
          <article key={c.key} className={`shop-service ${c.status === "pending" ? "shop-service-planned" : ""}`}>
            <div className="shop-service-top">
              <strong>{c.title}</strong>
              <Badge tone={STATUS_TONE[c.status] || "muted"}>{statusLabel(c.status, lang)}</Badge>
            </div>
            <p>{c.description}</p>
            <ul className="shop-caps">
              {Object.values(c.capabilities || {}).map((cap: any) => (
                <li key={cap.key} className={cap.enabled ? "shop-cap-on" : "shop-cap-off"}>
                  {pair(CAP_LABEL, cap.key, lang)}: {pair(CAP_STATUS, cap.status, lang)}
                </li>
              ))}
            </ul>
            {c.health?.last_error && <p className="shop-muted">{c.health.last_error}</p>}
            {c.status === "connected" && (
              <button className="btn btn-secondary" type="button" disabled={syncing === c.key} onClick={() => sync(c.key)}>
                {syncing === c.key ? t(lang, "Đang đồng bộ…", "Syncing…") : t(lang, "Đồng bộ", "Sync")}
              </button>
            )}
          </article>
        ))}
      </div>
      {mode === "sc-integrations" && health.data?.dead_letters?.length > 0 && (
        <Card title={t(lang, "Lỗi đồng bộ cần xử lý", "Sync errors to review")}>
          <ul className="shop-list">
            {health.data.dead_letters.map((d: any) => (
              <li key={d.id}><span>{d.connector}: {d.error}</span></li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

function StudioPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const list = useAsync(() => api<any>(`/shops/${shop.id}/commerce/content`), [shop.id]);
  const brand = useAsync(() => api<any>(`/shops/${shop.id}/commerce/brand`), [shop.id]);
  const [brief, setBrief] = useState(t(lang, "Tạo chiến dịch cho sản phẩm chủ lực trên Facebook, Instagram, TikTok và Shopee.", "Create a campaign for the main product on Facebook, Instagram, TikTok, and Shopee."));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true); setError(null);
    try {
      await api(`/shops/${shop.id}/commerce/content`, { method: "POST", json: { brief, platforms: ["facebook", "instagram", "tiktok", "shopee"], lang } });
      list.reload();
    } catch (e) { setError(errMsg(e)); }
    finally { setBusy(false); }
  };
  const submit = async (id: number) => {
    await api(`/shops/${shop.id}/commerce/content/${id}/submit`, { method: "POST", json: {} });
    list.reload();
  };
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Giọng thương hiệu", "Brand voice")}>
        {brand.data && <p>{brand.data.name} · {(lang === "en" && brand.data.tone === "thân thiện" ? "friendly" : brand.data.tone) || t(lang, "chưa đặt giọng", "tone not set")} · {brand.data.language}</p>}
      </Card>
      <Card title={t(lang, "Soạn một lần, Nana viết riêng từng kênh", "Write once. Nana adapts each channel.")}>
        <textarea rows={3} value={brief} onChange={(e) => setBrief(e.target.value)} />
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy} onClick={create}>{busy ? t(lang, "Đang soạn…", "Drafting…") : t(lang, "Soạn nháp", "Draft")}</button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
      </Card>
      {(list.data?.items || []).map((item: any) => (
        <Card key={item.id} title={item.title} actions={<Badge tone="muted">{item.status}</Badge>}>
          <p className="shop-muted">{item.brief}</p>
          <p className="shop-muted">{t(lang, "Hồ sơ chung", "Canonical record")}: {item.canonical_id ?? "—"}</p>
          <p className="shop-muted">{item.generation === "model" ? t(lang, "Nháp do model viết.", "Draft written by the model.") : t(lang, "Nháp theo mẫu. Chế độ thử nghiệm không gọi model.", "Template draft. Trial mode does not call a model.")}</p>
          {Object.values(item.variants || {}).map((v: any) => (
            <div key={v.platform} className="shop-post">
              <div className="shop-post-top"><strong>{v.platform}</strong><span className="shop-muted">{v.format}</span></div>
              <pre className="shop-pre">{v.body}</pre>
              <p className="shop-muted">{t(lang, "Đăng bài", "Publish")}: {pair(CAP_STATUS, v.publish?.status, lang)} — {v.publish?.reason}</p>
            </div>
          ))}
          {item.status === "draft" && (
            <button className="btn btn-secondary" type="button" onClick={() => submit(item.id)}>{t(lang, "Gửi duyệt, chưa đăng", "Send for approval, do not publish")}</button>
          )}
        </Card>
      ))}
    </div>
  );
}

function CalendarPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const [view, setView] = useState("week");
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/calendar?view=${view}`), [shop.id, view]);
  return (
    <div className="shop-stack">
      <div className="shop-subtabs">
        {["day", "week", "month"].map((v) => (
          <button key={v} type="button" className={`shop-subtab ${view === v ? "active" : ""}`} onClick={() => setView(v)}>
            {v === "day" ? t(lang, "Ngày", "Day") : v === "week" ? t(lang, "Tuần", "Week") : t(lang, "Tháng", "Month")}
          </button>
        ))}
      </div>
      <Card title={t(lang, "Lịch nội dung", "Content calendar")}>
        {data.error && <Notice kind="error">{data.error}</Notice>}
        <ul className="shop-list">
          {(data.data?.items || []).map((it: any) => (
            <li key={it.id}>
              <span>{fmtTime(it.at)} · {it.source} · {it.title}</span>
              <Badge tone={it.status === "failed" ? "bad" : it.status === "published" ? "ok" : "muted"}>{it.status}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

const INBOX_LIMITATIONS_EN: Record<string, string> = {
  "Shopee không cho bên thứ ba đọc chat người mua.": "Shopee does not allow third parties to read buyer chat.",
  "Threads không có tin nhắn trực tiếp.": "Threads has no direct messages.",
  "Nền tảng đang pending không xuất hiện như đã kết nối.": "A pending platform is not shown as connected.",
};

function InboxPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/inbox`), [shop.id, lang]);
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  return (
    <div className="shop-stack">
      <Card title={`${t(lang, "Hộp thư chung", "Shared inbox")} · ${data.data.unanswered} ${t(lang, "tin chờ", "waiting")}`}>
        {(data.data.limitations || []).map((l: string) => <p key={l} className="shop-muted">{lang === "en" ? (INBOX_LIMITATIONS_EN[l] || l) : l}</p>)}
        <ul className="shop-list">
          {(data.data.conversations || []).map((c: any) => (
            <li key={c.id}>
              <span>{c.platform} · {c.customer}: {c.preview}{c.canonical_id ? ` · #${c.canonical_id}` : ""}</span>
              <Badge tone={c.priority === "high" ? "warn" : "muted"}>{c.intent}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function ListeningPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/listening`), [shop.id]);
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Lắng nghe trên kênh đã được phép", "Listening on authorized channels")}>
        <p className="shop-muted">{data.data.brand_monitoring_public_web?.reason}</p>
        <div className="shop-kpis">
          {Object.entries(data.data.intents || {}).map(([k, v]) => (
            <div key={k}><span>{k}</span><strong>{String(v)}</strong></div>
          ))}
        </div>
      </Card>
      <Card title={t(lang, "Khiếu nại / cảm xúc xấu", "Complaints")}>
        <ul className="shop-list">
          {(data.data.complaints || []).map((c: any, i: number) => <li key={i}><span>{c.preview}</span></li>)}
        </ul>
      </Card>
    </div>
  );
}

function CampaignsPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/campaigns`), [shop.id]);
  const [busy, setBusy] = useState(false);
  const create = async () => {
    setBusy(true);
    try {
      await api(`/shops/${shop.id}/commerce/campaigns`, { method: "POST", json: { objective: "Tăng đơn", platforms: ["facebook", "shopee"], duration_days: 14 } });
      data.reload();
    } finally { setBusy(false); }
  };
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Quảng cáo", "Ads")} actions={<button className="btn btn-primary" type="button" disabled={busy} onClick={create}>{t(lang, "Lập kế hoạch", "Plan")}</button>}>
        <p>{data.data?.ads?.note}</p>
        <p className="shop-muted">{data.data?.ads?.roas_note}</p>
      </Card>
      {(data.data?.campaigns || []).map((c: any) => (
        <Card key={c.id} title={c.name} actions={<Badge tone="muted">{c.status}</Badge>}>
          <p>{c.objective} · {c.duration_days} {t(lang, "ngày", "days")}</p>
        </Card>
      ))}
    </div>
  );
}

function ProductsPane({ shop, lang, goto }: { shop: ShopSummary; lang: Lang; goto: (tab: string) => void }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/products`), [shop.id]);
  const pricing = useAsync(() => api<any>(`/shops/${shop.id}/commerce/pricing`), [shop.id]);
  const products = data.data?.products || [];
  return (
    <div className="shop-stack">
      <Card
        title={t(lang, "Danh mục thống nhất", "Unified catalog")}
        actions={
          <button type="button" className="btn btn-primary" onClick={() => goto("knowledge")}>
            {products.length === 0 ? t(lang, "Thêm sản phẩm", "Add product") : t(lang, "Sửa trong Kiến thức", "Edit in knowledge")}
          </button>
        }
      >
        <p className="shop-muted">{t(lang, "Giá và tồn do chủ shop sửa vẫn nằm trong kiến thức. SKU chỉ có trên sàn được đọc từ hồ sơ chung khi đã đồng bộ.", "Owner-edited price and stock stay in shop knowledge. A marketplace-only SKU is read from the canonical record after sync.")}</p>
        {data.data && products.length === 0 && <p className="shop-muted">{t(lang, "Chưa có sản phẩm. Thêm trong Kiến thức Shop để bot báo giá.", "No products yet. Add them in Shop knowledge so the bot can quote a price.")}</p>}
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead><tr><th>SKU</th><th>{t(lang, "Tên", "Name")}</th><th>{t(lang, "Giá", "Price")}</th><th>{t(lang, "Tồn", "Stock")}</th><th>{t(lang, "Hồ sơ chung", "Canonical record")}</th></tr></thead>
            <tbody>
              {products.map((p: any) => (
                <tr key={p.sku}><td>{p.sku}</td><td>{p.name}</td><td>{money(shop, lang, p.price)}</td><td>{p.stock ?? "—"}</td><td>{(p.listings || []).map((row: any) => row.canonical_id).filter(Boolean).join(", ") || "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title={t(lang, "Giá và biên", "Price and margin")}>
        <p className="shop-muted">{pricing.data?.methodology}</p>
        <p className="shop-muted">{pricing.data?.competitor_prices?.reason}</p>
      </Card>
    </div>
  );
}

function OrdersPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/orders`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Đơn đa kênh", "Channel orders")}>
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead><tr><th>{t(lang, "Đơn", "Order")}</th><th>{t(lang, "Kênh", "Channel")}</th><th>{t(lang, "Khách", "Customer")}</th><th>{t(lang, "Giá trị", "Value")}</th><th>{t(lang, "Trạng thái", "Status")}</th><th>{t(lang, "Hồ sơ chung", "Canonical record")}</th></tr></thead>
            <tbody>
              {(data.data?.orders || []).map((o: any) => (
                <tr key={o.id}><td>#{o.order_number}</td><td>{o.platform}</td><td>{o.customer_name}</td><td>{money(shop, lang, o.order_value)}</td><td>{o.fulfillment_status}</td><td>{o.canonical_id ?? "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title={t(lang, "Ngoại lệ", "Exceptions")}>
        <ul className="shop-list">
          {(data.data?.exceptions || []).map((e: any, i: number) => <li key={i}><span>{e.kind}: {e.detail}</span></li>)}
          {!data.data?.exceptions?.length && <li className="shop-muted">{t(lang, "Không có ngoại lệ.", "No exceptions.")}</li>}
        </ul>
        <p className="shop-muted">{t(lang, "Hoàn tiền và hủy đơn luôn cần bạn duyệt. Nana không tự làm.", "Refunds and cancellations always need your approval.")}</p>
      </Card>
    </div>
  );
}

function InventoryPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/inventory`), [shop.id]);
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Tồn kho", "Inventory")}>
        <p className="shop-muted">{data.data.policy}</p>
        <ul className="shop-list">
          {(data.data.items || []).map((it: any) => (
            <li key={it.sku}><span>{it.name}</span><strong>{it.stock ?? t(lang, "chưa rõ", "unknown")}</strong></li>
          ))}
        </ul>
      </Card>
      <Card title={t(lang, "Sắp hết / xung đột", "Low stock and conflicts")}>
        <ul className="shop-list">
          {(data.data.alerts || []).map((a: any) => <li key={a.sku}><span>{a.name} {t(lang, "còn", "left")} {a.stock}</span></li>)}
          {(data.data.conflicts || []).map((c: any, i: number) => <li key={i}><span>{c.sku}: catalog {c.catalog_stock} vs {c.platform} {c.platform_stock} ({c.resolution})</span></li>)}
        </ul>
      </Card>
    </div>
  );
}

function CustomersPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/customers`), [shop.id]);
  return (
    <Card title={t(lang, "Hồ sơ khách", "Customer records")}>
      <p className="shop-muted">{t(lang, "Chỉ gộp khi trùng số điện thoại hoặc cùng tài khoản trên cùng một kênh.", "Records merge only on the same phone number or the same account on the same channel.")}</p>
      <ul className="shop-list">
        {(data.data?.customers || []).map((c: any) => (
          <li key={c.id}><span>{c.name || t(lang, "Khách", "Customer")} · {c.orders} {t(lang, "đơn", "orders")}</span><strong>{c.lifetime_value == null ? "—" : money(shop, lang, c.lifetime_value)}</strong></li>
        ))}
      </ul>
    </Card>
  );
}

function AnalyticsPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/analytics`), [shop.id]);
  const [q, setQ] = useState(t(lang, "Kênh nào mang lại doanh thu cao nhất?", "Which channel brought the most revenue?"));
  const [ans, setAns] = useState<any>(null);
  const ask = async () => setAns(await api(`/shops/${shop.id}/commerce/analytics/ask`, { method: "POST", json: { question: q } }));
  if (!data.data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  const k = data.data.kpis;
  return (
    <div className="shop-stack">
      <Card title={t(lang, "Số liệu kinh doanh", "Business numbers")}>
        <div className="shop-kpis">
          <div><span>{t(lang, "Doanh thu", "Revenue")}</span><strong>{money(shop, lang, k.revenue)}</strong></div>
          <div><span>{t(lang, "Đơn", "Orders")}</span><strong>{k.orders}</strong></div>
          <div><span>{t(lang, "Giá trị đơn TB", "Average order")}</span><strong>{k.average_order_value == null ? "—" : money(shop, lang, k.average_order_value)}</strong></div>
          <div><span>{t(lang, "Lợi nhuận gộp", "Gross profit")}</span><strong>{k.gross_profit == null ? t(lang, "Chưa đủ dữ liệu", "Not enough data") : money(shop, lang, k.gross_profit)}</strong></div>
          <div><span>ROAS</span><strong>{k.roas == null ? t(lang, "Chưa đủ dữ liệu", "Not enough data") : k.roas}</strong></div>
        </div>
        <p className="shop-muted">{t(lang, "Còn thiếu để tính đủ lãi", "Still missing for a full profit figure")}: {(data.data.missing_fields || []).map((f: string) => pair(MISSING_LABEL, f, lang)).join(", ") || t(lang, "không", "none")}</p>
        <p className="shop-muted">{t(lang, "Doanh thu lấy từ đơn chưa hủy trong Nana. Lợi nhuận và ROAS chỉ hiện khi đã có giá vốn và chi phí quảng cáo.", "Revenue comes from orders that were not cancelled. Profit and ROAS appear only when cost and ad spend exist.")}</p>
      </Card>
      <Card title={t(lang, "Hỏi Nana", "Ask Nana")}>
        <input value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="shop-post-actions"><button className="btn btn-primary" type="button" onClick={ask}>{t(lang, "Hỏi", "Ask")}</button></div>
        {ans && <p>{ans.answer}</p>}
      </Card>
    </div>
  );
}

function AgentsPane({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/agents?lang=${lang}`), [shop.id, lang]);
  const tasks = useAsync(() => api<{ tasks: { id: number; agent_key: string; status: string; attempts: number; last_error: string }[] }>(`/shops/${shop.id}/commerce/workforce`), [shop.id]);
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string) => {
    setBusy(key);
    try {
      const queued = await api<{ job: { id: number } }>(`/shops/${shop.id}/commerce/jobs`, { method: "POST", json: { kind: "agent", agent_key: key, command: lang === "en" ? "Check the shop" : "Kiểm tra shop" } });
      for (let i = 0; i < 20; i += 1) {
        const got = await api<{ job: { status: string } }>(`/shops/${shop.id}/commerce/jobs/${queued.job.id}`);
        if (got.job.status === "done" || got.job.status === "failed") break;
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      data.reload();
      tasks.reload();
    } finally { setBusy(null); }
  };
  return (
    <div className="shop-stack">
      <div className="shop-services">
        {(data.data?.agents || []).map((a: any) => (
          <article key={a.key} className="shop-service">
            <div className="shop-service-top"><strong>{a.title}</strong></div>
            <p>{a.does}</p>
            <button className="btn btn-secondary" type="button" disabled={busy === a.key} onClick={() => run(a.key)}>{t(lang, "Chạy", "Run")}</button>
          </article>
        ))}
      </div>
      <Card title={t(lang, "Lịch sử việc", "Task history")}>
        <ul className="shop-list">
          {(tasks.data?.tasks || []).map((task) => (
            <li key={task.id}>
              <span>{task.agent_key} · {task.status} · {t(lang, "lần", "attempt")} {task.attempts}</span>
              <span className="shop-muted">{task.last_error || "—"}</span>
              {(task.status === "failed" || task.status === "blocked") && (
                <button type="button" className="shop-link" onClick={async () => {
                  await api(`/shops/${shop.id}/commerce/workforce/${task.id}/retry`, { method: "POST", json: {} });
                  tasks.reload();
                }}>{t(lang, "Chạy lại", "Retry")}</button>
              )}
            </li>
          ))}
        </ul>
      </Card>
      <Card title={t(lang, "Lần chạy gần đây", "Recent runs")}>
        <ul className="shop-list">
          {(data.data?.runs || []).map((r: any) => (
            <li key={r.id}><span>{r.agent_key} · {r.status}{r.result?.adqa?.available ? ` · ADQA ${r.result.adqa.dqs}` : ""}</span><span className="shop-muted">{fmtTime(r.created_at)}</span></li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

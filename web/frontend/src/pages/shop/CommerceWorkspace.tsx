import { useMemo, useState } from "react";
import { api, fmtTime, vnd, type ShopSummary } from "./shopApi";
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

type Props = { shop: ShopSummary; tab: string; goto: (tab: string) => void };

const CAP_LABEL: Record<string, string> = {
  inbound_messages: "Nhận tin nhắn",
  reply_messages: "Trả lời tin nhắn",
  inbound_comments: "Đọc bình luận",
  reply_comments: "Trả lời bình luận",
  private_reply: "Trả lời riêng",
  publish_post: "Đăng bài",
  schedule_post: "Hẹn giờ đăng",
  insights: "Thống kê",
  poll_replies: "Đọc trả lời",
  orders: "Đơn hàng",
  products: "Sản phẩm",
  reviews: "Đánh giá",
  chat: "Chat",
  video: "Video",
  webhooks: "Webhook",
  inventory: "Tồn kho",
  send_outside_24h: "Nhắn ngoài 24 giờ",
  direct_messages: "Tin nhắn trực tiếp",
  personal_zalo: "Zalo cá nhân",
};

const CAP_STATUS: Record<string, string> = {
  available: "làm được",
  flagged: "cần bật thêm",
  permission_dependent: "cần nền tảng duyệt",
  deferred: "chưa làm",
  pending: "chờ kết nối",
  not_possible: "nền tảng không cho",
  unsupported: "không hỗ trợ",
  prepare_only: "chỉ soạn nháp",
};

const MISSING_LABEL: Record<string, string> = {
  product_cost: "giá vốn",
  ad_spend: "chi phí quảng cáo",
  fulfillment_cost: "phí giao hàng",
  payment_fees: "phí thanh toán",
};

const STATUS_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "muted"> = {
  connected: "ok",
  pending: "warn",
  needs_reauth: "warn",
  not_connected: "muted",
  unavailable: "bad",
  error: "bad",
};

function statusLabel(s: string) {
  return (
    {
      connected: "Đã kết nối",
      pending: "Chờ kết nối chính thức",
      needs_reauth: "Cần ủy quyền lại",
      not_connected: "Chưa kết nối",
      unavailable: "Không khả dụng",
    }[s] || s
  );
}

export default function CommerceWorkspace({ shop, tab, goto }: Props) {
  if (tab === "sc-command") return <CommandPane shop={shop} />;
  if (tab === "sc-accounts" || tab === "sc-integrations" || tab === "sc-stores") return <ConnectorsPane shop={shop} mode={tab} />;
  if (tab === "sc-studio") return <StudioPane shop={shop} />;
  if (tab === "sc-calendar") return <CalendarPane shop={shop} />;
  if (tab === "sc-inbox") return <InboxPane shop={shop} />;
  if (tab === "sc-listening") return <ListeningPane shop={shop} />;
  if (tab === "sc-campaigns") return <CampaignsPane shop={shop} />;
  if (tab === "sc-products") return <ProductsPane shop={shop} />;
  if (tab === "sc-orders") return <OrdersPane shop={shop} />;
  if (tab === "sc-inventory") return <InventoryPane shop={shop} />;
  if (tab === "sc-customers") return <CustomersPane shop={shop} />;
  if (tab === "sc-analytics") return <AnalyticsPane shop={shop} />;
  if (tab === "sc-agents") return <AgentsPane shop={shop} />;
  return <OverviewPane shop={shop} goto={goto} />;
}

function OverviewPane({ shop, goto }: { shop: ShopSummary; goto: (t: string) => void }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/overview`), [shop.id]);
  if (data.error) return <Notice kind="error">{data.error}</Notice>;
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  const d = data.data;
  return (
    <div className="shop-stack">
      <Card title={`Xin chào ${shop.name}`}>
        <p>Một chỗ để xem kênh đã nối, đơn hàng, tin chờ trả lời và việc cần bạn duyệt. Không cần biết API.</p>
        <div className="shop-kpis">
          <div><span>Doanh thu (7 ngày)</span><strong>{vnd(d.sales?.revenue)}</strong></div>
          <div><span>Đơn</span><strong>{d.sales?.orders ?? "—"}</strong></div>
          <div><span>Tin chờ trả lời</span><strong>{d.unanswered_messages ?? 0}</strong></div>
          <div><span>Việc chờ duyệt</span><strong>{d.pending_approvals?.length ?? 0}</strong></div>
        </div>
        {d.sales?.gross_profit == null && (
          <p className="shop-muted">Chưa tính được lợi nhuận gộp vì thiếu giá vốn hoặc chi phí khác. Nana không bịa số.</p>
        )}
      </Card>
      <div className="shop-grid">
        <Card title="Kênh đã kết nối" className="shop-span-2">
          {d.connected_channels?.length ? (
            <ul className="shop-list">
              {d.connected_channels.map((c: any) => (
                <li key={c.key}><span>{c.title}</span><Badge tone="ok">{statusLabel(c.status)}</Badge></li>
              ))}
            </ul>
          ) : (
            <p className="shop-muted">Chưa nối kênh nào. Mở «Tích hợp» để xem kênh nào sẵn sàng.</p>
          )}
          <button type="button" className="shop-link" onClick={() => goto("sc-integrations")}>Xem tất cả tích hợp</button>
        </Card>
        <Card title="Nana đề xuất">
          <ul className="shop-list">
            {(d.recommendations || []).map((r: any, i: number) => (
              <li key={i}><span>{r.text}</span></li>
            ))}
          </ul>
        </Card>
        <Card title="Đơn gần đây" className="shop-span-2">
          <ul className="shop-list">
            {(d.recent_orders || []).slice(0, 6).map((o: any) => (
              <li key={o.id}><span>#{o.id} · {o.customer_name || "Khách"} · {o.platform || o.source}</span><strong>{vnd(o.total_amount)}</strong></li>
            ))}
            {!d.recent_orders?.length && <li className="shop-muted">Chưa có đơn.</li>}
          </ul>
        </Card>
        <Card title="Lịch nội dung">
          <ul className="shop-list">
            {(d.calendar || []).slice(0, 5).map((c: any) => (
              <li key={c.id}><span>{c.title}</span><Badge tone="muted">{c.status}</Badge></li>
            ))}
          </ul>
          <button type="button" className="shop-link" onClick={() => goto("sc-calendar")}>Mở lịch</button>
        </Card>
      </div>
    </div>
  );
}

function CommandResult({ data, intent }: { data: any; intent: string }) {
  if (!data) return null;
  if (intent === "unanswered") {
    return (
      <div>
        <p>Có <strong>{data.unanswered ?? 0}</strong> hội thoại đang chờ.</p>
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
        <div><span>Doanh thu</span><strong>{vnd(data.kpis.revenue)}</strong></div>
        <div><span>Đơn</span><strong>{data.kpis.orders}</strong></div>
        <div><span>Lợi nhuận gộp</span><strong>{data.kpis.gross_profit == null ? "Chưa đủ dữ liệu" : vnd(data.kpis.gross_profit)}</strong></div>
      </div>
    );
  }
  if (data.answer) return <p>{data.answer}</p>;
  if (data.title && data.variants) {
    return <p>Đã soạn nháp «{data.title}» cho {(data.platforms || []).join(", ")}. Chưa đăng.</p>;
  }
  if (data.content) return <p>Nháp đã gửi duyệt. Chưa đăng lên kênh nào.</p>;
  return <p className="shop-muted">Nana đã làm xong phần được phép. Mở đúng mục bên trái để xem chi tiết.</p>;
}

function CommandPane({ shop }: { shop: ShopSummary }) {
  const [text, setText] = useState("Tìm tin nhắn khách chưa trả lời");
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
      <Card title="Ra lệnh bằng lời thường">
        <p className="shop-muted">Ví dụ: «Hiệu suất cửa hàng tuần này», «Soạn lịch TikTok 30 ngày», «Tìm tin chưa trả lời».</p>
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy || !text.trim()} onClick={run}>{busy ? "Đang làm…" : "Làm giúp tôi"}</button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
      </Card>
      {result && (
        <Card title={`Kết quả · ${result.intent}`}>
          {result.approval_required && <Notice kind="info">Việc này cần bạn duyệt trước khi đăng, gửi hoặc đổi giá.</Notice>}
          <p className="shop-muted">Nana dùng dữ liệu shop thật. Kênh chưa nối sẽ hiện là chờ, không giả vờ thành công.</p>
          <CommandResult data={result.deliverable} intent={result.intent} />
        </Card>
      )}
    </div>
  );
}

function ConnectorsPane({ shop, mode }: { shop: ShopSummary; mode: string }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/connectors`), [shop.id]);
  const health = useAsync(() => api<any>(`/shops/${shop.id}/commerce/health`), [shop.id]);
  const items = useMemo(() => {
    const all = data.data?.connectors || [];
    if (mode === "sc-accounts") return all.filter((c: any) => c.category === "social");
    if (mode === "sc-stores") return all.filter((c: any) => c.category === "commerce");
    return all;
  }, [data.data, mode]);
  if (data.error) return <Notice kind="error">{data.error}</Notice>;
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  const title = mode === "sc-accounts" ? "Tài khoản mạng xã hội" : mode === "sc-stores" ? "Cửa hàng và sàn" : "Tích hợp";
  return (
    <div className="shop-stack">
      <Card title={title}>
        <p className="shop-muted">Mỗi kênh hiện đúng việc làm được. Kênh chưa có quyền đối tác sẽ ghi «chờ», không báo kết nối giả.</p>
      </Card>
      <div className="shop-services">
        {items.map((c: any) => (
          <article key={c.key} className={`shop-service ${c.status === "pending" ? "shop-service-planned" : ""}`}>
            <div className="shop-service-top">
              <strong>{c.title}</strong>
              <Badge tone={STATUS_TONE[c.status] || "muted"}>{statusLabel(c.status)}</Badge>
            </div>
            <p>{c.description}</p>
            <ul className="shop-caps">
              {Object.values(c.capabilities || {}).map((cap: any) => (
                <li key={cap.key} className={cap.enabled ? "shop-cap-on" : "shop-cap-off"}>
                  {CAP_LABEL[cap.key] || cap.key}: {CAP_STATUS[cap.status] || cap.status}
                </li>
              ))}
            </ul>
            {c.health?.last_error && <p className="shop-muted">{c.health.last_error}</p>}
          </article>
        ))}
      </div>
      {mode === "sc-integrations" && health.data?.dead_letters?.length > 0 && (
        <Card title="Lỗi đồng bộ cần xử lý">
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

function StudioPane({ shop }: { shop: ShopSummary }) {
  const list = useAsync(() => api<any>(`/shops/${shop.id}/commerce/content`), [shop.id]);
  const brand = useAsync(() => api<any>(`/shops/${shop.id}/commerce/brand`), [shop.id]);
  const [brief, setBrief] = useState("Tạo chiến dịch cho sản phẩm chủ lực trên Facebook, Instagram, TikTok và Shopee.");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const create = async () => {
    setBusy(true); setError(null);
    try {
      await api(`/shops/${shop.id}/commerce/content`, { method: "POST", json: { brief, platforms: ["facebook", "instagram", "tiktok", "shopee"] } });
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
      <Card title="Giọng thương hiệu">
        {brand.data && <p>{brand.data.name} · {brand.data.tone || "chưa đặt giọng"} · {brand.data.language}</p>}
      </Card>
      <Card title="Soạn một lần, Nana viết riêng từng kênh">
        <textarea rows={3} value={brief} onChange={(e) => setBrief(e.target.value)} />
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy} onClick={create}>{busy ? "Đang soạn…" : "Soạn nháp"}</button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
      </Card>
      {(list.data?.items || []).map((item: any) => (
        <Card key={item.id} title={item.title} actions={<Badge tone="muted">{item.status}</Badge>}>
          <p className="shop-muted">{item.brief}</p>
          {Object.values(item.variants || {}).map((v: any) => (
            <div key={v.platform} className="shop-post">
              <div className="shop-post-top"><strong>{v.platform}</strong><span className="shop-muted">{v.format}</span></div>
              <pre className="shop-pre">{v.body}</pre>
              <p className="shop-muted">Đăng bài: {CAP_STATUS[v.publish?.status] || v.publish?.status} — {v.publish?.reason}</p>
            </div>
          ))}
          {item.status === "draft" && (
            <button className="btn btn-secondary" type="button" onClick={() => submit(item.id)}>Gửi duyệt, chưa đăng</button>
          )}
        </Card>
      ))}
    </div>
  );
}

function CalendarPane({ shop }: { shop: ShopSummary }) {
  const [view, setView] = useState("week");
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/calendar?view=${view}`), [shop.id, view]);
  return (
    <div className="shop-stack">
      <div className="shop-subtabs">
        {["day", "week", "month"].map((v) => (
          <button key={v} type="button" className={`shop-subtab ${view === v ? "active" : ""}`} onClick={() => setView(v)}>
            {v === "day" ? "Ngày" : v === "week" ? "Tuần" : "Tháng"}
          </button>
        ))}
      </div>
      <Card title="Lịch nội dung">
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

function InboxPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/inbox`), [shop.id]);
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  return (
    <div className="shop-stack">
      <Card title={`Hộp thư chung · ${data.data.unanswered} tin chờ`}>
        {(data.data.limitations || []).map((l: string) => <p key={l} className="shop-muted">{l}</p>)}
        <ul className="shop-list">
          {(data.data.conversations || []).map((c: any) => (
            <li key={c.id}>
              <span>{c.platform} · {c.customer}: {c.preview}</span>
              <Badge tone={c.priority === "high" ? "warn" : "muted"}>{c.intent}</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

function ListeningPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/listening`), [shop.id]);
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  return (
    <div className="shop-stack">
      <Card title="Lắng nghe trên kênh đã được phép">
        <p className="shop-muted">{data.data.brand_monitoring_public_web?.reason}</p>
        <div className="shop-kpis">
          {Object.entries(data.data.intents || {}).map(([k, v]) => (
            <div key={k}><span>{k}</span><strong>{String(v)}</strong></div>
          ))}
        </div>
      </Card>
      <Card title="Khiếu nại / cảm xúc xấu">
        <ul className="shop-list">
          {(data.data.complaints || []).map((c: any, i: number) => <li key={i}><span>{c.preview}</span></li>)}
        </ul>
      </Card>
    </div>
  );
}

function CampaignsPane({ shop }: { shop: ShopSummary }) {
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
      <Card title="Quảng cáo" actions={<button className="btn btn-primary" type="button" disabled={busy} onClick={create}>Lập kế hoạch</button>}>
        <p>{data.data?.ads?.note}</p>
        <p className="shop-muted">{data.data?.ads?.roas_note}</p>
      </Card>
      {(data.data?.campaigns || []).map((c: any) => (
        <Card key={c.id} title={c.name} actions={<Badge tone="muted">{c.status}</Badge>}>
          <p>{c.objective} · {c.duration_days} ngày</p>
        </Card>
      ))}
    </div>
  );
}

function ProductsPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/products`), [shop.id]);
  const pricing = useAsync(() => api<any>(`/shops/${shop.id}/commerce/pricing`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title="Danh mục thống nhất">
        <p className="shop-muted">SKU lấy từ kiến thức shop. Listing sàn được đối chiếu, không tạo trùng một cách mù quáng.</p>
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead><tr><th>SKU</th><th>Tên</th><th>Giá</th><th>Tồn</th><th>Hồ sơ chung</th></tr></thead>
            <tbody>
              {(data.data?.products || []).map((p: any) => (
                <tr key={p.sku}><td>{p.sku}</td><td>{p.name}</td><td>{vnd(p.price)}</td><td>{p.stock ?? "—"}</td><td>{(p.listings || []).map((row: any) => row.canonical_id).filter(Boolean).join(", ") || "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Giá và biên">
        <p className="shop-muted">{pricing.data?.methodology}</p>
        <p className="shop-muted">{pricing.data?.competitor_prices?.reason}</p>
      </Card>
    </div>
  );
}

function OrdersPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/orders`), [shop.id]);
  return (
    <div className="shop-stack">
      <Card title="Đơn đa kênh">
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead><tr><th>Đơn</th><th>Kênh</th><th>Khách</th><th>Giá trị</th><th>Trạng thái</th><th>Hồ sơ chung</th></tr></thead>
            <tbody>
              {(data.data?.orders || []).map((o: any) => (
                <tr key={o.id}><td>#{o.order_number}</td><td>{o.platform}</td><td>{o.customer_name}</td><td>{vnd(o.order_value)}</td><td>{o.fulfillment_status}</td><td>{o.canonical_id ?? "—"}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Card title="Ngoại lệ">
        <ul className="shop-list">
          {(data.data?.exceptions || []).map((e: any, i: number) => <li key={i}><span>{e.kind}: {e.detail}</span></li>)}
          {!data.data?.exceptions?.length && <li className="shop-muted">Không có ngoại lệ.</li>}
        </ul>
        <p className="shop-muted">Hoàn tiền và hủy đơn luôn cần bạn duyệt. Nana không tự làm.</p>
      </Card>
    </div>
  );
}

function InventoryPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/inventory`), [shop.id]);
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  return (
    <div className="shop-stack">
      <Card title="Tồn kho">
        <p className="shop-muted">{data.data.policy}</p>
        <ul className="shop-list">
          {(data.data.items || []).map((it: any) => (
            <li key={it.sku}><span>{it.name}</span><strong>{it.stock ?? "chưa rõ"}</strong></li>
          ))}
        </ul>
      </Card>
      <Card title="Sắp hết / xung đột">
        <ul className="shop-list">
          {(data.data.alerts || []).map((a: any) => <li key={a.sku}><span>{a.name} còn {a.stock}</span></li>)}
          {(data.data.conflicts || []).map((c: any, i: number) => <li key={i}><span>{c.sku}: catalog {c.catalog_stock} vs {c.platform} {c.platform_stock} ({c.resolution})</span></li>)}
        </ul>
      </Card>
    </div>
  );
}

function CustomersPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/customers`), [shop.id]);
  return (
    <Card title="Hồ sơ khách">
      <p className="shop-muted">Chỉ gộp khi trùng số điện thoại hoặc cùng tài khoản trên cùng một kênh.</p>
      <ul className="shop-list">
        {(data.data?.customers || []).map((c: any) => (
          <li key={c.id}><span>{c.name || "Khách"} · {c.orders} đơn</span><strong>{c.lifetime_value == null ? "—" : vnd(c.lifetime_value)}</strong></li>
        ))}
      </ul>
    </Card>
  );
}

function AnalyticsPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/analytics`), [shop.id]);
  const [q, setQ] = useState("Kênh nào mang lại doanh thu cao nhất?");
  const [ans, setAns] = useState<any>(null);
  const ask = async () => setAns(await api(`/shops/${shop.id}/commerce/analytics/ask`, { method: "POST", json: { question: q } }));
  if (!data.data) return <p className="shop-muted">Đang tải…</p>;
  const k = data.data.kpis;
  return (
    <div className="shop-stack">
      <Card title="Số liệu kinh doanh">
        <div className="shop-kpis">
          <div><span>Doanh thu</span><strong>{vnd(k.revenue)}</strong></div>
          <div><span>Đơn</span><strong>{k.orders}</strong></div>
          <div><span>Giá trị đơn TB</span><strong>{k.average_order_value == null ? "—" : vnd(k.average_order_value)}</strong></div>
          <div><span>Lợi nhuận gộp</span><strong>{k.gross_profit == null ? "Chưa đủ dữ liệu" : vnd(k.gross_profit)}</strong></div>
          <div><span>ROAS</span><strong>{k.roas == null ? "Chưa đủ dữ liệu" : k.roas}</strong></div>
        </div>
        <p className="shop-muted">Còn thiếu để tính đủ lãi: {(data.data.missing_fields || []).map((f: string) => MISSING_LABEL[f] || f).join(", ") || "không"}</p>
        <p className="shop-muted">Doanh thu lấy từ đơn chưa hủy trong Nana. Lợi nhuận và ROAS chỉ hiện khi đã có giá vốn và chi phí quảng cáo.</p>
      </Card>
      <Card title="Hỏi Nana">
        <input value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="shop-post-actions"><button className="btn btn-primary" type="button" onClick={ask}>Hỏi</button></div>
        {ans && <p>{ans.answer}</p>}
      </Card>
    </div>
  );
}

function AgentsPane({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<any>(`/shops/${shop.id}/commerce/agents`), [shop.id]);
  const tasks = useAsync(() => api<{ tasks: { id: number; agent_key: string; status: string; attempts: number; last_error: string }[] }>(`/shops/${shop.id}/commerce/workforce`), [shop.id]);
  const [busy, setBusy] = useState<string | null>(null);
  const run = async (key: string) => {
    setBusy(key);
    try {
      const queued = await api<{ job: { id: number } }>(`/shops/${shop.id}/commerce/jobs`, { method: "POST", json: { kind: "agent", agent_key: key, command: "Kiểm tra shop" } });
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
            <button className="btn btn-secondary" type="button" disabled={busy === a.key} onClick={() => run(a.key)}>Chạy</button>
          </article>
        ))}
      </div>
      <Card title="Lịch sử việc">
        <ul className="shop-list">
          {(tasks.data?.tasks || []).map((task) => (
            <li key={task.id}>
              <span>{task.agent_key} · {task.status} · lần {task.attempts}</span>
              <span className="shop-muted">{task.last_error || "—"}</span>
              {(task.status === "failed" || task.status === "blocked") && (
                <button type="button" className="shop-link" onClick={async () => {
                  await api(`/shops/${shop.id}/commerce/workforce/${task.id}/retry`, { method: "POST", json: {} });
                  tasks.reload();
                }}>Chạy lại</button>
              )}
            </li>
          ))}
        </ul>
      </Card>
      <Card title="Lần chạy gần đây">
        <ul className="shop-list">
          {(data.data?.runs || []).map((r: any) => (
            <li key={r.id}><span>{r.agent_key} · {r.status}</span><span className="shop-muted">{fmtTime(r.created_at)}</span></li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

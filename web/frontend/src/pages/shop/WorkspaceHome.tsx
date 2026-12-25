import { useState } from "react";
import { api, vnd, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Lang = "vi" | "en";

const COPY = {
  vi: {
    hello: "Xin chào",
    prompt: "Hôm nay NARNA giúp gì cho việc kinh doanh của bạn?",
    ask: "Hỏi NARNA hoặc giao một việc...",
    run: "Chạy báo cáo 30 ngày",
    stores: "Cửa hàng",
    agents: "Đội ngũ",
    content: "Nội dung",
    analytics: "Phân tích",
    connected: "Kênh đã kết nối",
    none: "Chưa có kênh kết nối. Số liệu bên dưới chỉ lấy từ đơn đã lưu trong shop.",
    activity: "Việc gần đây",
    emptyActivity: "Chưa có việc nào được chạy.",
    revenue: "Doanh thu 7 ngày",
    orders: "Đơn",
    missing: "Lợi nhuận để trống khi thiếu giá vốn. NARNA không bịa số.",
    locale: "Ngôn ngữ, tiền tệ, múi giờ",
    save: "Lưu",
    mock: "Đang ở chế độ thử. Kết nối thật chỉ hiện khi nền tảng đã ủy quyền.",
  },
  en: {
    hello: "Hello",
    prompt: "What would you like NARNA to help you accomplish today?",
    ask: "Ask NARNA or assign a task...",
    run: "Run the 30-day review",
    stores: "Stores",
    agents: "Workforce",
    content: "Content",
    analytics: "Analytics",
    connected: "Connected channels",
    none: "No channel is connected. Figures below come only from orders already stored for this shop.",
    activity: "Recent work",
    emptyActivity: "No workforce task has run yet.",
    revenue: "Revenue, last 7 days",
    orders: "Orders",
    missing: "Profit stays blank when product cost is missing. NARNA does not invent the number.",
    locale: "Language, currency, timezone",
    save: "Save",
    mock: "Trial mode is on. A live connection appears only after the platform authorizes it.",
  },
} as const;

export default function WorkspaceHome({ shop, lang, goto }: { shop: ShopSummary; lang: Lang; goto: (t: string) => void }) {
  const t = COPY[lang];
  const overview = useAsync(() => api<any>(`/shops/${shop.id}/commerce/overview?lang=${lang}`), [shop.id, lang]);
  const tasks = useAsync(() => api<{ tasks: any[] }>(`/shops/${shop.id}/commerce/workforce`), [shop.id]);
  const locale = useAsync(() => api<{ language: string; currency: string; timezone: string }>(`/shops/${shop.id}/commerce/locale`), [shop.id]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<any>(null);
  const [draftLocale, setDraftLocale] = useState<{ language: string; currency: string; timezone: string } | null>(null);

  const loc = draftLocale || locale.data;
  const currency = loc?.currency || shop.currency || "VND";

  const money = (n: number | null | undefined) => {
    if (n == null) return "—";
    if (currency === "VND") return vnd(n);
    return new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", { style: "currency", currency }).format(n);
  };

  const run = async (brief: string) => {
    setBusy(true);
    setError(null);
    try {
      const out = await api<any>(`/shops/${shop.id}/commerce/north-star`, { method: "POST", json: { brief } });
      setResult(out);
      tasks.reload();
      overview.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const saveLocale = async () => {
    if (!loc) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/shops/${shop.id}/commerce/locale`, { method: "PUT", json: loc });
      locale.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  if (overview.error) return <Notice kind="error">{overview.error}</Notice>;
  const d = overview.data;

  return (
    <div className="shop-stack">
      <Card title={`${t.hello}, ${shop.name}`}>
        <p>{t.prompt}</p>
        <label className="shop-field">
          <span className="shop-field-label">{t.ask}</span>
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t.ask} />
        </label>
        <div className="shop-post-actions">
          <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(text)}>
            {t.run}
          </button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("assistant")}>
            {lang === "vi" ? "Mở trợ lý" : "Open assistant"}
          </button>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        {result?.summary && (
          <p>
            {t.revenue}: <strong>{money(result.summary.revenue)}</strong>
            {" · "}
            {t.orders}: <strong>{result.summary.orders}</strong>
            {" · "}
            {lang === "vi" ? "Chờ duyệt" : "Waiting approval"}: <strong>{result.summary.pending_approvals}</strong>
          </p>
        )}
      </Card>

      <div className="shop-kpis">
        <div><span>{t.stores}</span><strong>{d?.connected_channels?.length ?? "—"}</strong></div>
        <div><span>{t.agents}</span><strong>{tasks.data?.tasks?.length ?? "—"}</strong></div>
        <div><span>{t.analytics}</span><strong>{money(d?.sales?.revenue)}</strong></div>
        <div><span>{t.orders}</span><strong>{d?.sales?.orders ?? "—"}</strong></div>
      </div>

      <Card title={t.connected}>
        {d?.connected_channels?.length ? (
          <ul className="shop-list">
            {d.connected_channels.map((c: any) => (
              <li key={c.key}><span>{c.title}</span><Badge tone="ok">{c.status}</Badge></li>
            ))}
          </ul>
        ) : (
          <p className="shop-muted">{t.none}</p>
        )}
        {d?.sales?.gross_profit == null && <p className="shop-muted">{t.missing}</p>}
      </Card>

      <Card title={t.activity}>
        {tasks.data?.tasks?.length ? (
          <ul className="shop-list">
            {tasks.data.tasks.slice(0, 6).map((task) => (
              <li key={task.id}><span>{task.agent_key}</span><Badge tone={task.status === "failed" ? "bad" : "info"}>{task.status}</Badge></li>
            ))}
          </ul>
        ) : (
          <p className="shop-muted">{t.emptyActivity}</p>
        )}
      </Card>

      <Card title={t.locale}>
        {loc && (
          <div className="shop-form-grid">
            <label className="shop-field">
              <span className="shop-field-label">{lang === "vi" ? "Ngôn ngữ" : "Language"}</span>
              <select value={loc.language} onChange={(e) => setDraftLocale({ ...loc, language: e.target.value })}>
                <option value="vi">Tiếng Việt</option>
                <option value="en">English</option>
              </select>
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{lang === "vi" ? "Tiền tệ" : "Currency"}</span>
              <input value={loc.currency} onChange={(e) => setDraftLocale({ ...loc, currency: e.target.value.toUpperCase() })} />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{lang === "vi" ? "Múi giờ" : "Timezone"}</span>
              <input value={loc.timezone} onChange={(e) => setDraftLocale({ ...loc, timezone: e.target.value })} />
            </label>
          </div>
        )}
        <button type="button" className="btn btn-secondary" disabled={busy || !loc} onClick={saveLocale}>{t.save}</button>
      </Card>
    </div>
  );
}

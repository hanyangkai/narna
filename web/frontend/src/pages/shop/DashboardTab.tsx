import { lazy, Suspense, useState, type ReactNode } from "react";
import { Money, Num } from "../../components/fx/Num";
import "./crm.css";
import { ChannelLegend, HBar, MiniBars, Ring, RevenueBars, SplitBar } from "./charts";
import {
  channelColor, channelLabel, downloadCsv, fmtDuration, methodLabel, shippingLabel, shopDaysAgo, shopToday,
  type Dashboard, type Delta, type Granularity,
} from "./crmApi";
import { api, fmtTime, hasQuotaWindow, usageTone, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";
import { formatMoney } from "./shopApi";

const SortableList = lazy(() => import("../../components/dnd/SortableList")) as typeof import("../../components/dnd/SortableList").default;

type Preset = "7" | "30" | "90" | "month" | "custom";

function rangeFor(p: Preset, custom: { from: string; to: string }, tz: string): { from: string; to: string } {
  const to = shopToday(tz);
  if (p === "custom") return custom;
  if (p === "month") return { from: `${to.slice(0, 8)}01`, to };
  return { from: shopDaysAgo(Number(p) - 1, tz), to };
}

function DeltaTag({ v, invert = false, lang = "en" }: { v: Delta | undefined; invert?: boolean; lang?: Lang }) {
  const en = lang === "en";
  if (v === null || v === undefined) return <small className="shop-muted">{en ? "vs previous period: —" : "so với kỳ trước: —"}</small>;
  const good = invert ? v <= 0 : v >= 0;
  return (
    <small className={good ? "crm-up" : "crm-down"}>
      {v >= 0 ? "▲" : "▼"} {Math.abs(v).toLocaleString(en ? "en-US" : "vi-VN")}% <span className="shop-muted">{en ? "vs previous period" : "so với kỳ trước"}</span>
    </small>
  );
}

type KpiProps = { label: string; value: ReactNode; hint?: string; delta?: Delta; tone?: "alert"; lang?: Lang };

const KPI_ORDER = "narna_kpi_order";

function readKpiOrder(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KPI_ORDER) || "[]");
    return Array.isArray(saved) ? saved.filter((id): id is string => typeof id === "string") : [];
  } catch {
    return [];
  }
}

function Kpi({ label, value, hint, delta, tone, lang = "en" }: KpiProps) {
  return (
    <div className="crm-kpi">
      <span>{label}</span>
      <strong className={tone === "alert" ? "shop-stat-alert" : ""}>{value}</strong>
      {delta !== undefined ? <DeltaTag v={delta} lang={lang} /> : hint && <small className="shop-muted">{hint}</small>}
    </div>
  );
}

export default function DashboardTab({ shop, overview, goto, lang = "en" }: { shop: ShopSummary; overview: Overview; goto: (tab: string) => void; lang?: Lang }) {
  const en = lang === "en";
  const [preset, setPreset] = useState<Preset>("30");
  const tz = shop.timezone || "Asia/Ho_Chi_Minh";
  const [custom, setCustom] = useState({ from: shopDaysAgo(13, shop.timezone || "Asia/Ho_Chi_Minh"), to: shopToday(shop.timezone || "Asia/Ho_Chi_Minh") });
  const [gran, setGran] = useState<Granularity>("day");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [order, setOrder] = useState<string[]>(readKpiOrder);
  // A tile the saved order does not know yet goes last.
  const place = (id: string) => (order.includes(id) ? order.indexOf(id) : order.length);
  const { from, to } = rangeFor(preset, custom, tz);
  const dash = useAsync(
    () => api<Dashboard>(`/shops/${shop.id}/dashboard?from=${from}&to=${to}&granularity=${gran}`),
    [shop.id, from, to, gran],
  );
  const d = dash.data;
  const money = (n: number | null | undefined) => formatMoney(n, d?.currency || shop.currency || "VND", lang);

  const loadDemo = async (reset: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await api(`/shops/${shop.id}/crm/demo-data${reset ? "?reset=true" : ""}`, { method: "POST" });
      dash.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  const exportCsv = (kind: "orders" | "customers") =>
    downloadCsv(`/shops/${shop.id}/crm/export/${kind}.csv${kind === "orders" ? `?from=${from}&to=${to}` : ""}`, `${kind === "orders" ? "don-hang" : "khach-hang"}-${shop.id}.csv`).catch((e) =>
      setError(errMsg(e)),
    );

  const k = d?.kpis;
  const count = (n: number) => <Num value={n} lang={lang} />;
  const cash = (n: number | null | undefined) => <Money value={n} currency={d?.currency || shop.currency || "VND"} lang={lang} />;
  const tiles: (KpiProps & { id: string })[] = d && k ? [
    { id: "revenue", label: en ? "Revenue" : "Doanh thu", value: cash(k.revenue), delta: k.delta_pct.revenue },
    { id: "orders", label: en ? "Orders" : "Số đơn", value: count(k.orders), delta: k.delta_pct.orders },
    { id: "average", label: en ? "Average order" : "Giá trị đơn TB", value: cash(k.avg_order_value), delta: k.delta_pct.avg_order_value },
    { id: "conversion", label: en ? "Orders / conversations" : "Chốt đơn / hội thoại", value: <Num value={k.conversion_rate} lang={lang} suffix="%" />, delta: k.delta_pct.conversion_rate },
    { id: "phones", label: en ? "Phone numbers collected" : "SĐT thu được", value: count(k.phones_captured), hint: k.emails_captured ? `+ ${k.emails_captured} email` : en ? "from chats" : "từ tin nhắn của khách" },
    { id: "collect", label: en ? "To collect (unpaid + COD)" : "Cần thu (nợ + COD)", value: cash(d.receivables.total_outstanding), hint: `${d.receivables.unpaid_orders + d.receivables.cod_orders} ${en ? "orders" : "đơn"}`, tone: d.receivables.total_outstanding ? "alert" as const : undefined },
    { id: "vietqr", label: en ? "Received via VietQR" : "Tiền về qua VietQR", value: cash(d.payments.vietqr_received_amount), hint: `${d.payments.vietqr_received_count} ${en ? "payments" : "giao dịch"}` },
  ].sort((a, b) => place(a.id) - place(b.id)) : [];
  const maxCh = Math.max(1, ...(d?.by_channel.map((c) => c.revenue) ?? [0]));
  const maxProd = Math.max(1, ...(d?.top_products.map((p) => p.revenue) ?? [0]));
  const shipTotal = d ? Object.values(d.shipping.counts).reduce((a, b) => a + b, 0) : 0;

  return (
    <div className="shop-stack">
      <Card
        title={en ? "Business overview" : "Tổng quan kinh doanh"}
        actions={
          <>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => exportCsv("orders")}>
              {en ? "Export orders CSV" : "Xuất đơn hàng CSV"}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => exportCsv("customers")}>
              {en ? "Export customers CSV" : "Xuất khách hàng CSV"}
            </button>
          </>
        }
      >
        <div className="crm-filters">
          <div className="shop-chips" role="group" aria-label={en ? "Date range" : "Khoảng thời gian"}>
            {(
              [["7", en ? "7 days" : "7 ngày"], ["30", en ? "30 days" : "30 ngày"], ["90", en ? "90 days" : "90 ngày"], ["month", en ? "This month" : "Tháng này"], ["custom", en ? "Custom" : "Tùy chọn"]] as [Preset, string][]
            ).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={preset === key} className={`shop-chip ${preset === key ? "crm-chip-on" : ""}`} onClick={() => setPreset(key)}>
                {label}
              </button>
            ))}
          </div>
          <label className="crm-inline">
            <span className="shop-muted">{en ? "Group by" : "Nhóm theo"}</span>
            <select aria-label={en ? "Group by" : "Nhóm theo"} value={gran} onChange={(e) => setGran(e.target.value as Granularity)}>
              <option value="day">{en ? "Day" : "Ngày"}</option>
              <option value="week">{en ? "Week" : "Tuần"}</option>
              <option value="month">{en ? "Month" : "Tháng"}</option>
            </select>
          </label>
        </div>
        {preset === "custom" && (
          <div className="crm-dates">
            <label className="shop-field">
              <span className="shop-field-label">{en ? "From" : "Từ ngày"}</span>
              <input type="date" value={custom.from} max={custom.to} onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })} />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{en ? "To" : "Đến ngày"}</span>
              <input type="date" value={custom.to} min={custom.from} max={shopToday(tz)} onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })} />
            </label>
          </div>
        )}
        <p className="shop-muted crm-range">
          {from.split("-").reverse().join("/")} – {to.split("-").reverse().join("/")} ({d?.timezone || shop.timezone || "Asia/Ho_Chi_Minh"}){d ? ` · ${d.range.days} ${en ? "days" : "ngày"}` : ""}
        </p>
        {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
        {dash.error && <Notice kind="error">{dash.error}</Notice>}
        {d?.is_empty && (
          <Notice kind="info">
            {en ? "This shop has no conversations or orders yet, so the figures are empty." : "Shop chưa có hội thoại hay đơn hàng nào nên các chỉ số đang trống."}
            {overview.mode === "mock" && (
              <>
                {" "}
                <button type="button" className="shop-link" disabled={busy} onClick={() => loadDemo(false)}>
                  {en ? "Load sample data (simulated)" : "Nạp dữ liệu mẫu (giả lập)"}
                </button>
              </>
            )}
          </Notice>
        )}
        {overview.mode === "mock" && d && !d.is_empty && (
          <p className="shop-muted">
            {en ? "Trial mode: some rows may be simulated sample data (names marked sample, phones starting 09000)." : "Chế độ thử nghiệm: dữ liệu có thể là dữ liệu mẫu giả lập (tên “(mẫu)”, SĐT 09000…)."}{" "}
            <button type="button" className="shop-link" disabled={busy} onClick={() => loadDemo(true)}>
              {en ? "Reload sample data" : "Tạo lại dữ liệu mẫu"}
            </button>
          </p>
        )}
      </Card>

      {dash.loading && !d && <p className="shop-muted">{en ? "Loading figures…" : "Đang tải số liệu…"}</p>}

      {d && k && (
        <>
          <Suspense fallback={<div className="crm-kpis" />}>
            <SortableList
              as="div"
              rowAs="div"
              className="crm-kpis"
              items={tiles}
              idOf={(tile) => tile.id}
              onReorder={(next) => {
                const ids = next.map((tile) => tile.id);
                setOrder(ids);
                localStorage.setItem(KPI_ORDER, JSON.stringify(ids));
              }}
              handleLabel={en ? "Drag to reorder" : "Kéo để đổi thứ tự"}
              render={(tile) => <Kpi lang={lang} {...tile} />}
            />
          </Suspense>

          <Card title={en ? "Revenue over time" : "Doanh thu theo thời gian"}>
            <RevenueBars series={d.series} granularity={d.range.granularity} lang={lang} money={(n) => money(n)} />
            <ChannelLegend channels={d.by_channel.map((c) => c.channel)} lang={lang} />
          </Card>

          <div className="crm-two">
            <Card title={en ? "By sales channel" : "Theo kênh bán hàng"}>
              {d.by_channel.length === 0 && <p className="shop-muted">{en ? "No orders in this period." : "Chưa có đơn trong kỳ."}</p>}
              {d.by_channel.map((c) => (
                <HBar
                  key={c.channel}
                  label={channelLabel(c.channel, lang)}
                  value={c.revenue}
                  max={maxCh}
                  color={channelColor(c.channel)}
                  right={`${money(c.revenue)} · ${c.revenue_share_pct}%`}
                  sub={`${c.orders} ${en ? "orders" : "đơn"} · ${en ? "avg" : "TB"} ${money(c.avg_order_value)}${c.conversations ? ` · ${c.conversion_rate}% (${c.converted}/${c.conversations})` : ""}`}
                />
              ))}
            </Card>

            <Card title={en ? "Conversation to order" : "Chuyển đổi hội thoại → đơn"}>
              <div className="crm-conv">
                <Ring percent={d.conversion.conversion_rate} label={en ? "ordered" : "chốt đơn"} color="#0e4a5c" />
                <div>
                  <p>
                    <strong>{d.conversion.converted}</strong> / {d.conversion.conversations} {en ? "active conversations have an order" : "hội thoại hoạt động có đơn"}
                  </p>
                  <p className="shop-muted">{en ? "Marketplace orders (TikTok Shop, Shopee, Lazada) do not go through a conversation, so they are left out of this rate." : "Đơn từ sàn (TikTok Shop, Shopee, Lazada) không qua hội thoại nên không tính vào tỷ lệ này."}</p>
                </div>
              </div>
            </Card>
          </div>

          <div className="crm-two">
            <Card title={en ? "Best sellers" : "Sản phẩm bán chạy"}>
              {d.top_products.length === 0 && <p className="shop-muted">{en ? "No data yet." : "Chưa có dữ liệu."}</p>}
              {d.top_products.slice(0, 8).map((p) => (
                <HBar key={p.name} label={p.name} value={p.revenue} max={maxProd} right={money(p.revenue)} sub={`${p.qty} ${en ? "items" : "sản phẩm"} · ${p.orders} ${en ? "orders" : "đơn"}`} />
              ))}
            </Card>

            <Card title={en ? "New and returning customers" : "Khách mới và khách quay lại"} actions={<button type="button" className="shop-link" onClick={() => goto("customers")}>{en ? "Open customer list →" : "Mở danh sách khách →"}</button>}>
              <SplitBar a={d.customers.new_customers} b={d.customers.returning_customers} aLabel={en ? "New" : "Khách mới"} bLabel={en ? "Returning" : "Quay lại"} />
              <ul className="shop-list">
                <li>
                  <span>{en ? "New customer revenue" : "Doanh thu khách mới"}</span>
                  <strong>{money(d.customers.new_revenue)}</strong>
                </li>
                <li>
                  <span>{en ? "Returning customer revenue" : "Doanh thu khách quay lại"}</span>
                  <strong>{money(d.customers.returning_revenue)}</strong>
                </li>
                <li>
                  <span>{en ? "Repeat rate" : "Tỷ lệ mua lại"}</span>
                  <strong>{d.customers.repeat_rate}%</strong>
                </li>
                <li>
                  <span>{en ? "New contacts in this period" : "Liên hệ mới trong kỳ"}</span>
                  <strong>{k.new_contacts}</strong>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title={en ? "Unpaid and COD" : "Công nợ & COD chưa thu"}>
              <ul className="shop-list">
                <li>
                  <span>{en ? "Unpaid" : "Chưa thanh toán"}</span>
                  <strong>
                    {money(d.receivables.unpaid_amount)} <small className="shop-muted">({d.receivables.unpaid_orders} {en ? "orders" : "đơn"})</small>
                  </strong>
                </li>
                <li>
                  <span>{en ? "COD pending" : "COD chờ thu"}</span>
                  <strong>
                    {money(d.receivables.cod_amount)} <small className="shop-muted">({d.receivables.cod_orders} {en ? "orders" : "đơn"})</small>
                  </strong>
                </li>
                {d.receivables.unknown_payment_orders > 0 && (
                  <li>
                    <span className="shop-muted">{en ? "Orders with no payment recorded" : "Đơn chưa ghi nhận thanh toán"}</span>
                    <span>{d.receivables.unknown_payment_orders}</span>
                  </li>
                )}
              </ul>
              <p className="shop-muted">{en ? "Counted across every uncanceled order, not only this date range." : "Tính trên toàn bộ đơn chưa hủy, không phụ thuộc khoảng thời gian."}</p>
            </Card>

            <Card title={en ? "Money received" : "Tiền đã về"}>
              <ul className="shop-list">
                <li>
                  <span>VietQR</span>
                  <strong>{money(d.payments.vietqr_received_amount)}</strong>
                </li>
                {d.payments.by_method
                  .filter((m) => m.method !== "vietqr")
                  .map((m) => (
                    <li key={m.method}>
                      <span>{methodLabel(m.method, lang)}</span>
                      <span>
                        {money(m.amount)} <small className="shop-muted">({m.count})</small>
                      </span>
                    </li>
                  ))}
                <li>
                  <span>
                    <strong>{en ? "Total received" : "Tổng đã thu"}</strong>
                  </span>
                  <strong>{money(d.payments.total_received_amount)}</strong>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title={en ? "Delivery status" : "Trạng thái giao hàng"}>
              {shipTotal === 0 && <p className="shop-muted">{en ? "No orders in this period." : "Chưa có đơn trong kỳ."}</p>}
              <div className="crm-ship">
                {Object.entries(d.shipping.counts).map(([s, n]) => (
                  <div key={s} className={`crm-ship-${s}`}>
                    <strong>{n}</strong>
                    <span>{shippingLabel(s, lang)}</span>
                  </div>
                ))}
              </div>
              {d.shipping.inferred > 0 && <p className="shop-muted">{en ? `${d.shipping.inferred} orders have no tracking code, so status is inferred from the order status.` : `${d.shipping.inferred} đơn chưa có mã vận đơn nên trạng thái được suy ra từ trạng thái đơn.`}</p>}
            </Card>

            <Card title={en ? "Bot replies" : "Trợ lý bot trả lời"}>
              <div className="crm-conv">
                <Ring percent={d.bot.auto_rate} label={en ? "automatic" : "tự động"} />
                <div className="crm-bot">
                  <p>
                    <strong>{d.bot.bot_replies.toLocaleString(en ? "en-US" : "vi-VN")}</strong> {en ? "bot messages · " : "tin do bot · "}<strong>{d.bot.human_replies.toLocaleString(en ? "en-US" : "vi-VN")}</strong> {en ? "your messages" : "tin do bạn"}
                  </p>
                  <p className="shop-muted">{d.bot.customer_messages.toLocaleString(en ? "en-US" : "vi-VN")} {en ? "customer messages" : "tin từ khách"}</p>
                </div>
              </div>
              <ul className="shop-list">
                <li>
                  <span>{en ? "Bot response (median)" : "Phản hồi của bot (trung vị)"}</span>
                  <strong>{fmtDuration(d.bot.response_time.bot.median_seconds, lang)}</strong>
                </li>
                <li>
                  <span>{en ? "Your response (median)" : "Phản hồi của bạn (trung vị)"}</span>
                  <strong>{fmtDuration(d.bot.response_time.human.median_seconds, lang)}</strong>
                </li>
                <li>
                  <span>{en ? "Waiting for a person" : "Đang chờ người xử lý"}</span>
                  <span>
                    {d.bot.needs_human_now > 0 ? <Badge tone="bad">{d.bot.needs_human_now}</Badge> : <Badge tone="ok">0</Badge>}{" "}
                    <button type="button" className="shop-link" onClick={() => goto("content")}>{en ? "Open inbox" : "Mở hộp thư"}</button>
                  </span>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title={en ? "AI usage" : "Hạn mức AI"}>
              {(() => {
                const session = hasQuotaWindow(d.quota.session) ? d.quota.session : null;
                const week = hasQuotaWindow(d.quota.week) ? d.quota.week : null;
                return (
                  <>
                    <p className="shop-muted">{overview.plan.name}{d.quota.renewal_at ? (en ? ` · renews ${fmtTime(d.quota.renewal_at, lang)}` : ` · gia hạn ${fmtTime(d.quota.renewal_at, lang)}`) : ""}</p>
                    {session && week ? (
                      <>
                        <div className="shop-quota-nums">
                          <span>{en
                            ? `Current session: ${Math.round(session.percent)}% — resets at ${fmtTime(session.reset_at, lang)}`
                            : `Phiên hiện tại: ${Math.round(session.percent)}% — làm mới lúc ${fmtTime(session.reset_at, lang)}`}</span>
                          <Badge tone={usageTone(session.percent)}>{Math.round(session.percent)}%</Badge>
                        </div>
                        <div className="shop-bar" role="progressbar" aria-valuenow={Math.min(session.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
                          <div className={`shop-bar-fill shop-bar-${usageTone(session.percent)}`} style={{ width: `${Math.min(session.percent, 100)}%` }} />
                        </div>
                        <div className="shop-quota-nums">
                          <span>{en
                            ? `This week: ${Math.round(week.percent)}% — resets ${fmtTime(week.reset_at, lang)}`
                            : `Tuần này: ${Math.round(week.percent)}% — làm mới ${fmtTime(week.reset_at, lang)}`}</span>
                          <Badge tone={usageTone(week.percent)}>{Math.round(week.percent)}%</Badge>
                        </div>
                        <div className="shop-bar" role="progressbar" aria-valuenow={Math.min(week.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
                          <div className={`shop-bar-fill shop-bar-${usageTone(week.percent)}`} style={{ width: `${Math.min(week.percent, 100)}%` }} />
                        </div>
                      </>
                    ) : (
                      <p className="shop-muted">{en ? `Usage ${Math.round(d.quota.percent)}%` : `Hạn mức ${Math.round(d.quota.percent)}%`}</p>
                    )}
                    <button type="button" className="shop-link" onClick={() => goto("billing")}>{en ? "Upgrade" : "Nâng cấp"}</button>
                  </>
                );
              })()}
              <MiniBars items={d.quota_history.map((h) => ({ label: h.period, value: h.ai_replies }))} />
            </Card>

            <Card title={en ? "Customer follow-ups" : "Việc cần làm với khách"}>
              <div className="crm-conv">
                <div className={`shop-stat ${d.followups.due ? "shop-stat-alert" : ""}`}>{d.followups.due}</div>
                <div>
                  <p>{en ? "reminders due" : "nhắc việc đã đến hạn"}</p>
                  <p className="shop-muted">{d.followups.open} {en ? "open reminders" : "nhắc việc đang mở"}</p>
                </div>
              </div>
              <button type="button" className="shop-link" onClick={() => goto("customers")}>
                {en ? "View customers →" : "Xem khách hàng →"}
              </button>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

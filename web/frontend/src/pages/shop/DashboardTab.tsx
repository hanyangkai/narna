import { useState } from "react";
import "./crm.css";
import { ChannelLegend, HBar, MiniBars, Ring, RevenueBars, SplitBar } from "./charts";
import {
  channelColor, channelLabel, downloadCsv, fmtDuration, METHOD_LABEL, SHIPPING_LABEL, vndShort, vnDaysAgo, vnToday,
  type Dashboard, type Delta, type Granularity,
} from "./crmApi";
import { api, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Preset = "7" | "30" | "90" | "month" | "custom";

function rangeFor(p: Preset, custom: { from: string; to: string }): { from: string; to: string } {
  const to = vnToday();
  if (p === "custom") return custom;
  if (p === "month") return { from: `${to.slice(0, 8)}01`, to };
  return { from: vnDaysAgo(Number(p) - 1), to };
}

function DeltaTag({ v, invert = false }: { v: Delta | undefined; invert?: boolean }) {
  if (v === null || v === undefined) return <small className="shop-muted">so với kỳ trước: —</small>;
  const good = invert ? v <= 0 : v >= 0;
  return (
    <small className={good ? "crm-up" : "crm-down"}>
      {v >= 0 ? "▲" : "▼"} {Math.abs(v).toLocaleString("vi-VN")}% <span className="shop-muted">so với kỳ trước</span>
    </small>
  );
}

function Kpi({ label, value, hint, delta, tone }: { label: string; value: string; hint?: string; delta?: Delta; tone?: "alert" }) {
  return (
    <div className="crm-kpi">
      <span>{label}</span>
      <strong className={tone === "alert" ? "shop-stat-alert" : ""}>{value}</strong>
      {delta !== undefined ? <DeltaTag v={delta} /> : hint && <small className="shop-muted">{hint}</small>}
    </div>
  );
}

export default function DashboardTab({ shop, overview, goto }: { shop: ShopSummary; overview: Overview; goto: (tab: string) => void }) {
  const [preset, setPreset] = useState<Preset>("30");
  const [custom, setCustom] = useState({ from: vnDaysAgo(13), to: vnToday() });
  const [gran, setGran] = useState<Granularity>("day");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const { from, to } = rangeFor(preset, custom);
  const dash = useAsync(
    () => api<Dashboard>(`/shops/${shop.id}/dashboard?from=${from}&to=${to}&granularity=${gran}`),
    [shop.id, from, to, gran],
  );
  const d = dash.data;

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
  const maxCh = Math.max(1, ...(d?.by_channel.map((c) => c.revenue) ?? [0]));
  const maxProd = Math.max(1, ...(d?.top_products.map((p) => p.revenue) ?? [0]));
  const shipTotal = d ? Object.values(d.shipping.counts).reduce((a, b) => a + b, 0) : 0;

  return (
    <div className="shop-stack">
      <Card
        title="Tổng quan kinh doanh"
        actions={
          <>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => exportCsv("orders")}>
              Xuất đơn hàng CSV
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => exportCsv("customers")}>
              Xuất khách hàng CSV
            </button>
          </>
        }
      >
        <div className="crm-filters">
          <div className="shop-chips" role="group" aria-label="Khoảng thời gian">
            {(
              [["7", "7 ngày"], ["30", "30 ngày"], ["90", "90 ngày"], ["month", "Tháng này"], ["custom", "Tùy chọn"]] as [Preset, string][]
            ).map(([key, label]) => (
              <button key={key} type="button" aria-pressed={preset === key} className={`shop-chip ${preset === key ? "crm-chip-on" : ""}`} onClick={() => setPreset(key)}>
                {label}
              </button>
            ))}
          </div>
          <label className="crm-inline">
            <span className="shop-muted">Nhóm theo</span>
            <select aria-label="Nhóm theo" value={gran} onChange={(e) => setGran(e.target.value as Granularity)}>
              <option value="day">Ngày</option>
              <option value="week">Tuần</option>
              <option value="month">Tháng</option>
            </select>
          </label>
        </div>
        {preset === "custom" && (
          <div className="crm-dates">
            <label className="shop-field">
              <span className="shop-field-label">Từ ngày</span>
              <input type="date" value={custom.from} max={custom.to} onChange={(e) => e.target.value && setCustom({ ...custom, from: e.target.value })} />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Đến ngày</span>
              <input type="date" value={custom.to} min={custom.from} max={vnToday()} onChange={(e) => e.target.value && setCustom({ ...custom, to: e.target.value })} />
            </label>
          </div>
        )}
        <p className="shop-muted crm-range">
          {from.split("-").reverse().join("/")} – {to.split("-").reverse().join("/")} (giờ Việt Nam){d ? ` · ${d.range.days} ngày` : ""}
        </p>
        {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
        {dash.error && <Notice kind="error">{dash.error}</Notice>}
        {d?.is_empty && (
          <Notice kind="info">
            Shop chưa có hội thoại hay đơn hàng nào nên các chỉ số đang trống.
            {overview.mode === "mock" && (
              <>
                {" "}
                <button type="button" className="shop-link" disabled={busy} onClick={() => loadDemo(false)}>
                  Nạp dữ liệu mẫu (giả lập)
                </button>
              </>
            )}
          </Notice>
        )}
        {overview.mode === "mock" && d && !d.is_empty && (
          <p className="shop-muted">
            Chế độ thử nghiệm: dữ liệu có thể là dữ liệu mẫu giả lập (tên “(mẫu)”, SĐT 09000…).{" "}
            <button type="button" className="shop-link" disabled={busy} onClick={() => loadDemo(true)}>
              Tạo lại dữ liệu mẫu
            </button>
          </p>
        )}
      </Card>

      {dash.loading && !d && <p className="shop-muted">Đang tải số liệu…</p>}

      {d && k && (
        <>
          <div className="crm-kpis">
            <Kpi label="Doanh thu" value={vndShort(k.revenue)} delta={k.delta_pct.revenue} />
            <Kpi label="Số đơn" value={k.orders.toLocaleString("vi-VN")} delta={k.delta_pct.orders} />
            <Kpi label="Giá trị đơn TB" value={vndShort(k.avg_order_value)} delta={k.delta_pct.avg_order_value} />
            <Kpi label="Chốt đơn / hội thoại" value={`${k.conversion_rate}%`} delta={k.delta_pct.conversion_rate} />
            <Kpi label="Cần thu (nợ + COD)" value={vndShort(d.receivables.total_outstanding)} hint={`${d.receivables.unpaid_orders + d.receivables.cod_orders} đơn`} tone={d.receivables.total_outstanding ? "alert" : undefined} />
            <Kpi label="Tiền về qua VietQR" value={vndShort(d.payments.vietqr_received_amount)} hint={`${d.payments.vietqr_received_count} giao dịch`} />
          </div>

          <Card title="Doanh thu theo thời gian">
            <RevenueBars series={d.series} granularity={d.range.granularity} />
            <ChannelLegend channels={d.by_channel.map((c) => c.channel)} />
          </Card>

          <div className="crm-two">
            <Card title="Theo kênh bán hàng">
              {d.by_channel.length === 0 && <p className="shop-muted">Chưa có đơn trong kỳ.</p>}
              {d.by_channel.map((c) => (
                <HBar
                  key={c.channel}
                  label={channelLabel(c.channel)}
                  value={c.revenue}
                  max={maxCh}
                  color={channelColor(c.channel)}
                  right={`${vndShort(c.revenue)} · ${c.revenue_share_pct}%`}
                  sub={`${c.orders} đơn · TB ${vndShort(c.avg_order_value)}${c.conversations ? ` · chốt ${c.conversion_rate}% (${c.converted}/${c.conversations} hội thoại)` : ""}`}
                />
              ))}
            </Card>

            <Card title="Chuyển đổi hội thoại → đơn">
              <div className="crm-conv">
                <Ring percent={d.conversion.conversion_rate} label="chốt đơn" color="#0e4a5c" />
                <div>
                  <p>
                    <strong>{d.conversion.converted}</strong> / {d.conversion.conversations} hội thoại hoạt động có đơn
                  </p>
                  <p className="shop-muted">Đơn từ sàn (TikTok Shop, Shopee, Lazada) không qua hội thoại nên không tính vào tỷ lệ này.</p>
                </div>
              </div>
            </Card>
          </div>

          <div className="crm-two">
            <Card title="Sản phẩm bán chạy">
              {d.top_products.length === 0 && <p className="shop-muted">Chưa có dữ liệu.</p>}
              {d.top_products.slice(0, 8).map((p) => (
                <HBar key={p.name} label={p.name} value={p.revenue} max={maxProd} right={vndShort(p.revenue)} sub={`${p.qty} sản phẩm · ${p.orders} đơn`} />
              ))}
            </Card>

            <Card title="Khách mới và khách quay lại" actions={<button type="button" className="shop-link" onClick={() => goto("customers")}>Mở danh sách khách →</button>}>
              <SplitBar a={d.customers.new_customers} b={d.customers.returning_customers} aLabel="Khách mới" bLabel="Quay lại" />
              <ul className="shop-list">
                <li>
                  <span>Doanh thu khách mới</span>
                  <strong>{vndShort(d.customers.new_revenue)}</strong>
                </li>
                <li>
                  <span>Doanh thu khách quay lại</span>
                  <strong>{vndShort(d.customers.returning_revenue)}</strong>
                </li>
                <li>
                  <span>Tỷ lệ mua lại</span>
                  <strong>{d.customers.repeat_rate}%</strong>
                </li>
                <li>
                  <span>Liên hệ mới trong kỳ</span>
                  <strong>{k.new_contacts}</strong>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title="Công nợ & COD chưa thu">
              <ul className="shop-list">
                <li>
                  <span>Chưa thanh toán</span>
                  <strong>
                    {vndShort(d.receivables.unpaid_amount)} <small className="shop-muted">({d.receivables.unpaid_orders} đơn)</small>
                  </strong>
                </li>
                <li>
                  <span>COD chờ thu</span>
                  <strong>
                    {vndShort(d.receivables.cod_amount)} <small className="shop-muted">({d.receivables.cod_orders} đơn)</small>
                  </strong>
                </li>
                {d.receivables.unknown_payment_orders > 0 && (
                  <li>
                    <span className="shop-muted">Đơn chưa ghi nhận thanh toán</span>
                    <span>{d.receivables.unknown_payment_orders}</span>
                  </li>
                )}
              </ul>
              <p className="shop-muted">Tính trên toàn bộ đơn chưa hủy, không phụ thuộc khoảng thời gian.</p>
            </Card>

            <Card title="Tiền đã về">
              <ul className="shop-list">
                <li>
                  <span>VietQR</span>
                  <strong>{vndShort(d.payments.vietqr_received_amount)}</strong>
                </li>
                {d.payments.by_method
                  .filter((m) => m.method !== "vietqr")
                  .map((m) => (
                    <li key={m.method}>
                      <span>{METHOD_LABEL[m.method] ?? m.method}</span>
                      <span>
                        {vndShort(m.amount)} <small className="shop-muted">({m.count})</small>
                      </span>
                    </li>
                  ))}
                <li>
                  <span>
                    <strong>Tổng đã thu</strong>
                  </span>
                  <strong>{vndShort(d.payments.total_received_amount)}</strong>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title="Trạng thái giao hàng">
              {shipTotal === 0 && <p className="shop-muted">Chưa có đơn trong kỳ.</p>}
              <div className="crm-ship">
                {Object.entries(d.shipping.counts).map(([s, n]) => (
                  <div key={s} className={`crm-ship-${s}`}>
                    <strong>{n}</strong>
                    <span>{SHIPPING_LABEL[s] ?? s}</span>
                  </div>
                ))}
              </div>
              {d.shipping.inferred > 0 && <p className="shop-muted">{d.shipping.inferred} đơn chưa có mã vận đơn nên trạng thái được suy ra từ trạng thái đơn.</p>}
            </Card>

            <Card title="Trợ lý bot trả lời">
              <div className="crm-conv">
                <Ring percent={d.bot.auto_rate} label="tự động" />
                <div className="crm-bot">
                  <p>
                    <strong>{d.bot.bot_replies.toLocaleString("vi-VN")}</strong> tin do bot · <strong>{d.bot.human_replies.toLocaleString("vi-VN")}</strong> tin do bạn
                  </p>
                  <p className="shop-muted">{d.bot.customer_messages.toLocaleString("vi-VN")} tin từ khách</p>
                </div>
              </div>
              <ul className="shop-list">
                <li>
                  <span>Phản hồi của bot (trung vị)</span>
                  <strong>{fmtDuration(d.bot.response_time.bot.median_seconds)}</strong>
                </li>
                <li>
                  <span>Phản hồi của bạn (trung vị)</span>
                  <strong>{fmtDuration(d.bot.response_time.human.median_seconds)}</strong>
                </li>
                <li>
                  <span>Đang chờ người xử lý</span>
                  <span>
                    {d.bot.needs_human_now > 0 ? <Badge tone="bad">{d.bot.needs_human_now}</Badge> : <Badge tone="ok">0</Badge>}{" "}
                    <button type="button" className="shop-link" onClick={() => goto("content")}>Mở hộp thư</button>
                  </span>
                </li>
              </ul>
            </Card>
          </div>

          <div className="crm-two">
            <Card title="Hạn mức tin nhắn AI">
              <div className="shop-quota-nums">
                <strong>{d.quota.used.toLocaleString("vi-VN")}</strong> / {d.quota.limit.toLocaleString("vi-VN")} tin
                <Badge tone={d.quota.percent >= 100 ? "bad" : d.quota.percent >= 80 ? "warn" : "ok"}>{d.quota.percent}%</Badge>
              </div>
              <div className="shop-bar" role="progressbar" aria-valuenow={Math.min(d.quota.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
                <div className={`shop-bar-fill shop-bar-${d.quota.percent >= 100 ? "bad" : d.quota.percent >= 80 ? "warn" : "ok"}`} style={{ width: `${Math.min(d.quota.percent, 100)}%` }} />
              </div>
              <p className="shop-muted">Tháng {d.quota.period} · gói {d.quota.plan}</p>
              <MiniBars items={d.quota_history.map((h) => ({ label: h.period, value: h.ai_replies }))} />
            </Card>

            <Card title="Việc cần làm với khách">
              <div className="crm-conv">
                <div className={`shop-stat ${d.followups.due ? "shop-stat-alert" : ""}`}>{d.followups.due}</div>
                <div>
                  <p>nhắc việc đã đến hạn</p>
                  <p className="shop-muted">{d.followups.open} nhắc việc đang mở</p>
                </div>
              </div>
              <button type="button" className="shop-link" onClick={() => goto("customers")}>
                Xem khách hàng →
              </button>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}

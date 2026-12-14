import { useEffect, useRef, useState } from "react";
import "./crm.css";
import {
  channelLabel, downloadCsv, METHOD_LABEL, PAYMENT_LABEL, SEGMENT_LABEL, SHIPPING_LABEL, vndShort,
  type CustomerDetail, type CustomerList, type CustomerRow, type TimelineEvent,
} from "./crmApi";
import { api, fmtTime, vnd, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

const SEG_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "muted"> = { new: "info", returning: "ok", vip: "warn", unpaid: "bad", inactive: "muted", lead: "muted" };
const SEGMENTS = ["new", "returning", "vip", "unpaid", "inactive", "lead"] as const;
const EV_ICON: Record<string, string> = { message: "💬", order: "🧾", payment: "💰", shipment: "🚚", note: "📝", reminder: "⏰" };

function Segments({ seg }: { seg: string[] }) {
  return (
    <span className="crm-tags">
      {seg.map((s) => (
        <Badge key={s} tone={SEG_TONE[s] ?? "muted"}>
          {SEGMENT_LABEL[s] ?? s}
        </Badge>
      ))}
    </span>
  );
}

function toIsoLocal(v: string): string {
  return v.length === 16 ? `${v}:00` : v;
}

function Detail({ shop, cid, back, onChanged, onGone, others }: { shop: ShopSummary; cid: number; back: () => void; onChanged: () => void; onGone: () => void; others: CustomerRow[] }) {
  const base = `/shops/${shop.id}/crm`;
  const det = useAsync(() => api<{ customer: CustomerDetail }>(`${base}/customers/${cid}`), [shop.id, cid]);
  const tl = useAsync(() => api<{ events: TimelineEvent[] }>(`${base}/customers/${cid}/timeline?limit=60`), [shop.id, cid]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [rem, setRem] = useState({ text: "", due: "" });
  const [tags, setTags] = useState("");
  const [mergeId, setMergeId] = useState("");
  const c = det.data?.customer;

  useEffect(() => {
    if (c) setTags(c.tags.join(", "));
  }, [c?.id, c?.tags.join("|")]); // eslint-disable-line react-hooks/exhaustive-deps

  const refresh = () => {
    det.reload();
    tl.reload();
    onChanged();
  };
  const run = async (fn: () => Promise<unknown>) => {
    setError(null);
    try {
      await fn();
      refresh();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  if (det.error) return <Notice kind="error">{det.error}</Notice>;
  if (!c) return <p className="shop-muted">Đang tải…</p>;
  const mergeable = others.filter((o) => o.id !== c.id);

  return (
    <Card title={c.display_name} className="crm-sticky" actions={<Segments seg={c.segments} />}>
      <button type="button" className="shop-link crm-only-narrow" onClick={back}>↓ Xuống danh sách khách</button>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-kpis">
        <div><span>Tổng chi tiêu (LTV)</span><strong>{vndShort(c.ltv)}</strong></div>
        <div><span>Số đơn</span><strong>{c.orders}</strong></div>
        <div><span>Đơn TB</span><strong>{vndShort(c.avg_order_value)}</strong></div>
        <div><span>Còn nợ</span><strong className={c.outstanding ? "crm-danger" : ""}>{vndShort(c.outstanding)}</strong></div>
      </div>
      <p className="shop-muted">
        {c.phone || "Chưa có SĐT"} · Xuất hiện {fmtTime(c.first_seen_at)} · Gần nhất {fmtTime(c.last_activity_at)}
      </p>
      <div className="crm-tags">
        {c.identities.map((i) => (
          <Badge key={i.id}>{i.kind === "phone" ? `SĐT ${i.value}` : `${channelLabel(i.channel || "")}: ${i.value}`}</Badge>
        ))}
      </div>

      <h4 className="crm-sub">Thẻ</h4>
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          run(() => api(`${base}/customers/${cid}`, { method: "PATCH", json: { tags: tags.split(",").map((t) => t.trim()).filter(Boolean) } }));
        }}
      >
        <input aria-label="Thẻ khách hàng" placeholder="Khách quen, Hay đổi trả…" value={tags} onChange={(e) => setTags(e.target.value)} />
        <button className="btn btn-secondary btn-sm" type="submit">Lưu thẻ</button>
      </form>

      <h4 className="crm-sub">Nhắc việc</h4>
      {c.reminders.map((r) => (
        <div key={r.id} className="crm-note">
          <div>
            <p style={{ textDecoration: r.done_at ? "line-through" : "none" }}>{r.text}</p>
            <small className={r.overdue ? "crm-danger" : "shop-muted"}>{r.done_at ? "Đã xong" : r.overdue ? "Quá hạn · " : "Hạn "}{!r.done_at && fmtTime(r.due_at)}</small>
          </div>
          <div className="crm-row">
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => run(() => api(`${base}/reminders/${r.id}`, { method: "PATCH", json: { done: !r.done_at } }))}>
              {r.done_at ? "Mở lại" : "Xong"}
            </button>
            <button className="shop-x" type="button" aria-label="Xóa nhắc việc" onClick={() => run(() => api(`${base}/reminders/${r.id}`, { method: "DELETE" }))}>✕</button>
          </div>
        </div>
      ))}
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            await api(`${base}/customers/${cid}/reminders`, { method: "POST", json: { text: rem.text, due_at: toIsoLocal(rem.due) } });
            setRem({ text: "", due: "" });
          });
        }}
      >
        <input aria-label="Nội dung nhắc việc" placeholder="Gọi hỏi thăm sau khi nhận hàng…" value={rem.text} onChange={(e) => setRem({ ...rem, text: e.target.value })} />
        <input aria-label="Hạn nhắc việc" type="datetime-local" value={rem.due} onChange={(e) => setRem({ ...rem, due: e.target.value })} />
        <button className="btn btn-primary btn-sm" type="submit" disabled={!rem.text.trim() || !rem.due}>Thêm</button>
      </form>

      <h4 className="crm-sub">Ghi chú của chủ shop</h4>
      {c.notes.map((n) => (
        <div key={n.id} className="crm-note">
          <div>
            <p>{n.text}</p>
            <small className="shop-muted">{fmtTime(n.created_at)}</small>
          </div>
          <button className="shop-x" type="button" aria-label="Xóa ghi chú" onClick={() => run(() => api(`${base}/customers/${cid}/notes/${n.id}`, { method: "DELETE" }))}>✕</button>
        </div>
      ))}
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            await api(`${base}/customers/${cid}/notes`, { method: "POST", json: { text: note } });
            setNote("");
          });
        }}
      >
        <input aria-label="Ghi chú mới" placeholder="Thêm ghi chú…" value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn btn-primary btn-sm" type="submit" disabled={!note.trim()}>Lưu</button>
      </form>

      <h4 className="crm-sub">Đơn hàng gần đây</h4>
      {c.recent_orders.length === 0 && <p className="shop-muted">Chưa có đơn.</p>}
      <ul className="shop-list">
        {c.recent_orders.slice(0, 6).map((o) => (
          <li key={o.id}>
            <span>
              <strong>#{o.id}</strong> · {channelLabel(o.channel)} · {vnd(o.total)}
              <br />
              <small className="shop-muted">
                {fmtTime(o.created_at)} · {o.payment_status ? PAYMENT_LABEL[o.payment_status] : "Chưa ghi nhận thanh toán"}
                {o.payment_method ? ` (${METHOD_LABEL[o.payment_method] ?? o.payment_method})` : ""}
                {o.shipping_status ? ` · ${SHIPPING_LABEL[o.shipping_status] ?? o.shipping_status}` : ""}
              </small>
            </span>
            {o.status !== "canceled" && o.payment_status !== "paid" && (
              <button className="btn btn-secondary btn-sm" type="button" onClick={() => run(() => api(`${base}/orders/${o.id}`, { method: "PATCH", json: { payment_status: "paid" } }))}>
                Đã nhận tiền
              </button>
            )}
          </li>
        ))}
      </ul>

      <h4 className="crm-sub">Dòng thời gian</h4>
      {tl.loading && !tl.data && <p className="shop-muted">Đang tải…</p>}
      <ul className="crm-timeline">
        {tl.data?.events.map((e, i) => (
          <li key={`${e.type}-${e.at}-${i}`} className="crm-ev">
            <span className="crm-ev-ico" aria-hidden>{EV_ICON[e.type]}</span>
            <div>
              <strong>{e.title}</strong> <small>{fmtTime(e.at)}</small>
              {e.detail && <p>{e.detail}</p>}
            </div>
          </li>
        ))}
        {tl.data && tl.data.events.length === 0 && <li className="shop-muted">Chưa có hoạt động.</li>}
      </ul>

      <h4 className="crm-sub">Gộp hồ sơ</h4>
      <p className="shop-muted">Cùng SĐT thì hệ thống tự gộp. Nếu một người dùng nhiều tài khoản (không có SĐT chung), gộp thủ công tại đây.</p>
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          const src = mergeable.find((o) => String(o.id) === mergeId);
          if (src && window.confirm(`Gộp “${src.display_name}” vào “${c.display_name}”? Thao tác không hoàn tác được.`)) {
            run(async () => {
              await api(`${base}/customers/${cid}/merge`, { method: "POST", json: { source_id: src.id } });
              setMergeId("");
            });
          }
        }}
      >
        <select aria-label="Hồ sơ cần gộp vào" value={mergeId} onChange={(e) => setMergeId(e.target.value)}>
          <option value="">Chọn hồ sơ để gộp vào đây…</option>
          {mergeable.slice(0, 200).map((o) => (
            <option key={o.id} value={o.id}>
              {o.display_name} {o.phone ? `· ${o.phone}` : `· ${o.channels.map(channelLabel).join("/")}`}
            </option>
          ))}
        </select>
        <button className="btn btn-secondary btn-sm" type="submit" disabled={!mergeId}>Gộp</button>
      </form>

      <h4 className="crm-sub">Quyền riêng tư</h4>
      <button
        className="btn btn-secondary btn-sm crm-danger"
        type="button"
        onClick={() => {
          if (window.confirm("Xóa vĩnh viễn khách này cùng hội thoại, ghi chú, nhắc việc và thông tin cá nhân trong đơn hàng?")) {
            run(async () => {
              await api(`${base}/customers/${cid}`, { method: "DELETE" });
              onGone();
            });
          }
        }}
      >
        Xóa dữ liệu khách hàng
      </button>
    </Card>
  );
}

export default function CustomersTab({ shop }: { shop: ShopSummary }) {
  const [segment, setSegment] = useState("");
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState("ltv");
  const [sel, setSel] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const detailRef = useRef<HTMLDivElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const narrow = () => window.matchMedia("(max-width: 1099px)").matches;
  useEffect(() => {
    if (sel !== null && narrow()) detailRef.current?.scrollIntoView({ block: "start" });
  }, [sel]);
  const list = useAsync(
    () => api<CustomerList>(`/shops/${shop.id}/crm/customers?limit=200&sort=${sort}${segment ? `&segment=${segment}` : ""}${query ? `&q=${encodeURIComponent(query)}` : ""}`),
    [shop.id, segment, query, sort],
  );
  const all = useAsync(() => api<CustomerList>(`/shops/${shop.id}/crm/customers?limit=200&sort=name`), [shop.id]);
  const d = list.data;
  const reloadAll = () => {
    list.reload();
    all.reload();
  };

  return (
    <div className="shop-stack">
      <Card
        title="Khách hàng"
        actions={
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadCsv(`/shops/${shop.id}/crm/export/customers.csv${segment ? `?segment=${segment}` : ""}`, `khach-hang-${shop.id}.csv`).catch((e) => setError(errMsg(e)))}>
            Xuất CSV
          </button>
        }
      >
        <div className="crm-toolbar">
          <form className="crm-search" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
            <input type="search" aria-label="Tìm khách hàng" placeholder="Tìm theo tên, SĐT, thẻ…" value={q} onChange={(e) => setQ(e.target.value)} />
            <select aria-label="Sắp xếp" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="ltv">Chi tiêu cao nhất</option>
              <option value="recent">Hoạt động gần nhất</option>
              <option value="orders">Nhiều đơn nhất</option>
              <option value="name">Tên A–Z</option>
            </select>
            <button className="btn btn-primary btn-sm" type="submit">Tìm</button>
          </form>
          <div className="shop-chips" role="group" aria-label="Phân khúc">
            <button type="button" aria-pressed={segment === ""} className={`shop-chip ${segment === "" ? "crm-chip-on" : ""}`} onClick={() => setSegment("")}>
              Tất cả{all.data ? ` (${all.data.total})` : ""}
            </button>
            {SEGMENTS.map((s) => (
              <button key={s} type="button" aria-pressed={segment === s} className={`shop-chip ${segment === s ? "crm-chip-on" : ""}`} onClick={() => setSegment(s)}>
                {SEGMENT_LABEL[s]}
                {s === "inactive" && d ? ` ${d.thresholds.inactive_days}+ ngày` : ""} ({all.data?.segment_counts[s] ?? 0})
              </button>
            ))}
          </div>
          {d && (
            <p className="shop-muted">
              VIP: tổng chi tiêu từ {vndShort(d.thresholds.vip_min)} · Mới: xuất hiện trong 30 ngày qua và có tối đa 1 đơn · Lâu không mua: đã từng mua, không hoạt động {d.thresholds.inactive_days}+ ngày
            </p>
          )}
        </div>
        {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
        {list.error && <Notice kind="error">{list.error}</Notice>}
      </Card>

      <div className={`crm-split-view ${sel !== null ? "crm-has-sel" : ""}`}>
        <div ref={listRef}>
          {list.loading && !d && <p className="shop-muted">Đang tải…</p>}
          {d && d.customers.length === 0 && (
            <Card>
              <p className="shop-muted">Chưa có khách nào trong phân khúc này. Khách sẽ tự xuất hiện khi họ nhắn tin hoặc chốt đơn.</p>
            </Card>
          )}
          <ul className="crm-cards">
            {d?.customers.map((c) => (
              <li key={c.id}>
                <button type="button" className={`crm-card ${sel === c.id ? "crm-card-on" : ""}`} onClick={() => setSel(c.id)} aria-pressed={sel === c.id}>
                  <span className="crm-card-top">
                    <strong className="shop-clip">{c.display_name}</strong>
                    <span>{vndShort(c.ltv)}</span>
                  </span>
                  <span className="crm-card-meta">
                    <span>{c.phone || "Chưa có SĐT"}</span>
                    <span>{c.orders} đơn</span>
                    <span>{c.channels.map(channelLabel).join(" · ")}</span>
                    <span>{fmtTime(c.last_activity_at)}</span>
                  </span>
                  <span className="crm-tags">
                    <Segments seg={c.segments} />
                    {c.tags.map((t) => (
                      <Badge key={t} tone="muted">{t}</Badge>
                    ))}
                    {c.due_reminders > 0 && <Badge tone="bad">⏰ {c.due_reminders} nhắc việc</Badge>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {d && d.total > d.customers.length && <p className="shop-muted">Hiển thị {d.customers.length}/{d.total} khách. Dùng tìm kiếm hoặc xuất CSV để xem đầy đủ.</p>}
        </div>
        <div ref={detailRef} className="crm-detail-wrap">
          {sel !== null ? (
            <Detail back={() => listRef.current?.scrollIntoView({ block: "start" })} shop={shop} cid={sel} others={all.data?.customers ?? []} onChanged={reloadAll} onGone={() => { setSel(null); reloadAll(); }} />
          ) : (
            d && d.customers.length > 0 && <p className="shop-muted">Chọn một khách để xem hồ sơ, dòng thời gian, ghi chú và nhắc việc.</p>
          )}
        </div>
      </div>
    </div>
  );
}

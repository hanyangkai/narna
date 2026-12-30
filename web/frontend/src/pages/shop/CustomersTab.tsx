import SheetImport from "./SheetImport";
import { useEffect, useRef, useState } from "react";
import "./crm.css";
import {
  channelLabel, downloadCsv, methodLabel, paymentLabel, segmentLabel, shippingLabel,
  type CustomerDetail, type CustomerList, type CustomerRow, type TimelineEvent,
} from "./crmApi";
import FollowupsCard from "./FollowupsCard";
import { api, fmtTime, formatMoney, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";

const SEG_TONE: Record<string, "ok" | "warn" | "bad" | "info" | "muted"> = { new: "info", returning: "ok", vip: "warn", unpaid: "bad", inactive: "muted", lead: "muted" };
const SEGMENTS = ["new", "returning", "vip", "unpaid", "inactive", "lead"] as const;
/** Tags NARNA adds itself when a customer leaves a phone or email (crm/leads.py). */
const LEAD_TAGS = ["Đã để lại SĐT", "Đã để lại email"];
const EV_ICON: Record<string, string> = { message: "💬", order: "🧾", payment: "💰", shipment: "🚚", note: "📝", reminder: "⏰" };

function Segments({ seg, lang = "en" }: { seg: string[]; lang?: Lang }) {
  return (
    <span className="crm-tags">
      {seg.map((s) => (
        <Badge key={s} tone={SEG_TONE[s] ?? "muted"}>
          {segmentLabel(s, lang)}
        </Badge>
      ))}
    </span>
  );
}

function toIsoLocal(v: string): string {
  return v.length === 16 ? `${v}:00` : v;
}

function Detail({ shop, cid, back, onChanged, onGone, others, lang }: { shop: ShopSummary; cid: number; back: () => void; onChanged: () => void; onGone: () => void; others: CustomerRow[]; lang: Lang }) {
  const en = lang === "en";
  const money = (n: number | null | undefined) => formatMoney(n, shop.currency || "VND", lang);
  const base = `/shops/${shop.id}/crm`;
  const det = useAsync(() => api<{ customer: CustomerDetail }>(`${base}/customers/${cid}`), [shop.id, cid]);
  const tl = useAsync(() => api<{ events: TimelineEvent[] }>(`${base}/customers/${cid}/timeline?limit=60&lang=${lang}`), [shop.id, cid, lang]);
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
  if (!c) return <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>;
  const mergeable = others.filter((o) => o.id !== c.id);

  return (
    <Card title={c.display_name} className="crm-sticky" actions={<Segments seg={c.segments} lang={lang} />}>
      <button type="button" className="shop-link crm-only-narrow" onClick={back}>{en ? "↓ Back to customer list" : "↓ Xuống danh sách khách"}</button>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-kpis">
        <div><span>{en ? "Lifetime spend" : "Tổng chi tiêu (LTV)"}</span><strong>{money(c.ltv)}</strong></div>
        <div><span>{en ? "Orders" : "Số đơn"}</span><strong>{c.orders}</strong></div>
        <div><span>{en ? "Average order" : "Đơn TB"}</span><strong>{money(c.avg_order_value)}</strong></div>
        <div><span>{en ? "Outstanding" : "Còn nợ"}</span><strong className={c.outstanding ? "crm-danger" : ""}>{money(c.outstanding)}</strong></div>
      </div>
      <p className="shop-muted">
        {c.phone ? <a href={`tel:${c.phone}`}>{c.phone}</a> : en ? "No phone" : "Chưa có SĐT"}{c.email && <> · <a href={`mailto:${c.email}`}>{c.email}</a></>} · {en ? "First seen" : "Xuất hiện"} {fmtTime(c.first_seen_at, lang)} · {en ? "Last active" : "Gần nhất"} {fmtTime(c.last_activity_at, lang)}
      </p>
      <div className="crm-tags">
        {c.identities.map((i) => (
          <Badge key={i.id}>{i.kind === "phone" ? `${en ? "Phone" : "SĐT"} ${i.value}` : i.kind === "email" ? `Email ${i.value}` : `${channelLabel(i.channel || "", lang)}: ${i.value}`}</Badge>
        ))}
      </div>

      {c.asked && c.asked.length > 0 && (
        <p>{en ? "Asked about" : "Đã hỏi"}: {c.asked.join(", ")}</p>
      )}

      <h4 className="crm-sub">{en ? "Tags" : "Thẻ"}</h4>
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          run(() => api(`${base}/customers/${cid}`, { method: "PATCH", json: { tags: tags.split(",").map((t) => t.trim()).filter(Boolean) } }));
        }}
      >
        <input aria-label={en ? "Customer tags" : "Thẻ khách hàng"} placeholder={en ? "Regular, returns often…" : "Khách quen, Hay đổi trả…"} value={tags} onChange={(e) => setTags(e.target.value)} />
        <button className="btn btn-secondary btn-sm" type="submit">{en ? "Save tags" : "Lưu thẻ"}</button>
      </form>

      <h4 className="crm-sub">{en ? "Reminders" : "Nhắc việc"}</h4>
      {c.reminders.map((r) => (
        <div key={r.id} className="crm-note">
          <div>
            <p style={{ textDecoration: r.done_at ? "line-through" : "none" }}>{r.text}</p>
            <small className={r.overdue ? "crm-danger" : "shop-muted"}>{r.done_at ? (en ? "Done" : "Đã xong") : r.overdue ? (en ? "Overdue · " : "Quá hạn · ") : en ? "Due " : "Hạn "}{!r.done_at && fmtTime(r.due_at, lang)}</small>
          </div>
          <div className="crm-row">
            <button className="btn btn-secondary btn-sm" type="button" onClick={() => run(() => api(`${base}/reminders/${r.id}`, { method: "PATCH", json: { done: !r.done_at } }))}>
              {r.done_at ? (en ? "Reopen" : "Mở lại") : en ? "Done" : "Xong"}
            </button>
            <button className="shop-x" type="button" aria-label={en ? "Delete reminder" : "Xóa nhắc việc"} onClick={() => run(() => api(`${base}/reminders/${r.id}`, { method: "DELETE" }))}>✕</button>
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
        <input aria-label={en ? "Reminder text" : "Nội dung nhắc việc"} placeholder={en ? "Call after delivery…" : "Gọi hỏi thăm sau khi nhận hàng…"} value={rem.text} onChange={(e) => setRem({ ...rem, text: e.target.value })} />
        <input aria-label={en ? "Reminder due time" : "Hạn nhắc việc"} type="datetime-local" value={rem.due} onChange={(e) => setRem({ ...rem, due: e.target.value })} />
        <button className="btn btn-primary btn-sm" type="submit" disabled={!rem.text.trim() || !rem.due}>{en ? "Add" : "Thêm"}</button>
      </form>

      <h4 className="crm-sub">{en ? "Owner notes" : "Ghi chú của chủ shop"}</h4>
      {c.notes.map((n) => (
        <div key={n.id} className="crm-note">
          <div>
            <p>{n.text}</p>
            <small className="shop-muted">{fmtTime(n.created_at, lang)}</small>
          </div>
          <button className="shop-x" type="button" aria-label={en ? "Delete note" : "Xóa ghi chú"} onClick={() => run(() => api(`${base}/customers/${cid}/notes/${n.id}`, { method: "DELETE" }))}>✕</button>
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
        <input aria-label={en ? "New note" : "Ghi chú mới"} placeholder={en ? "Add a note…" : "Thêm ghi chú…"} value={note} onChange={(e) => setNote(e.target.value)} />
        <button className="btn btn-primary btn-sm" type="submit" disabled={!note.trim()}>{en ? "Save" : "Lưu"}</button>
      </form>

      <h4 className="crm-sub">{en ? "Recent orders" : "Đơn hàng gần đây"}</h4>
      {c.recent_orders.length === 0 && <p className="shop-muted">{en ? "No orders yet." : "Chưa có đơn."}</p>}
      <ul className="shop-list">
        {c.recent_orders.slice(0, 6).map((o) => (
          <li key={o.id}>
            <span>
              <strong>#{o.id}</strong> · {channelLabel(o.channel, lang)} · {money(o.total)}
              <br />
              <small className="shop-muted">
                {fmtTime(o.created_at, lang)} · {o.payment_status ? paymentLabel(o.payment_status, lang) : en ? "Payment not recorded" : "Chưa ghi nhận thanh toán"}
                {o.payment_method ? ` (${methodLabel(o.payment_method, lang)})` : ""}
                {o.shipping_status ? ` · ${shippingLabel(o.shipping_status, lang)}` : ""}
              </small>
            </span>
            {o.status !== "canceled" && o.payment_status !== "paid" && (
              <button className="btn btn-secondary btn-sm" type="button" onClick={() => run(() => api(`${base}/orders/${o.id}`, { method: "PATCH", json: { payment_status: "paid" } }))}>
                {en ? "Mark paid" : "Đã nhận tiền"}
              </button>
            )}
          </li>
        ))}
      </ul>

      <h4 className="crm-sub">{en ? "Timeline" : "Dòng thời gian"}</h4>
      {tl.loading && !tl.data && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
      <ul className="crm-timeline">
        {tl.data?.events.map((e, i) => (
          <li key={`${e.type}-${e.at}-${i}`} className="crm-ev">
            <span className="crm-ev-ico" aria-hidden>{EV_ICON[e.type]}</span>
            <div>
              <strong>{e.title}</strong> <small>{fmtTime(e.at, lang)}</small>
              {e.detail && <p>{e.detail}</p>}
            </div>
          </li>
        ))}
        {tl.data && tl.data.events.length === 0 && <li className="shop-muted">{en ? "No activity yet." : "Chưa có hoạt động."}</li>}
      </ul>

      <h4 className="crm-sub">{en ? "Merge profiles" : "Gộp hồ sơ"}</h4>
      <p className="shop-muted">{en ? "Matching phone numbers are merged automatically. If one person uses several accounts without a shared phone, merge them here." : "Cùng SĐT thì hệ thống tự gộp. Nếu một người dùng nhiều tài khoản (không có SĐT chung), gộp thủ công tại đây."}</p>
      <form
        className="crm-row"
        onSubmit={(e) => {
          e.preventDefault();
          const src = mergeable.find((o) => String(o.id) === mergeId);
          if (src && window.confirm(en ? `Merge “${src.display_name}” into “${c.display_name}”? This cannot be undone.` : `Gộp “${src.display_name}” vào “${c.display_name}”? Thao tác không hoàn tác được.`)) {
            run(async () => {
              await api(`${base}/customers/${cid}/merge`, { method: "POST", json: { source_id: src.id } });
              setMergeId("");
            });
          }
        }}
      >
        <select aria-label={en ? "Profile to merge" : "Hồ sơ cần gộp vào"} value={mergeId} onChange={(e) => setMergeId(e.target.value)}>
          <option value="">{en ? "Choose a profile to merge here…" : "Chọn hồ sơ để gộp vào đây…"}</option>
          {mergeable.slice(0, 200).map((o) => (
            <option key={o.id} value={o.id}>
              {o.display_name} {o.phone ? `· ${o.phone}` : `· ${o.channels.map((ch) => channelLabel(ch, lang)).join("/")}`}
            </option>
          ))}
        </select>
        <button className="btn btn-secondary btn-sm" type="submit" disabled={!mergeId}>{en ? "Merge" : "Gộp"}</button>
      </form>

      <h4 className="crm-sub">{en ? "Privacy" : "Quyền riêng tư"}</h4>
      <button
        className="btn btn-secondary btn-sm crm-danger"
        type="button"
        onClick={() => {
          if (window.confirm(en ? "Permanently delete this customer, including conversations, notes, reminders, and personal details on orders?" : "Xóa vĩnh viễn khách này cùng hội thoại, ghi chú, nhắc việc và thông tin cá nhân trong đơn hàng?")) {
            run(async () => {
              await api(`${base}/customers/${cid}`, { method: "DELETE" });
              onGone();
            });
          }
        }}
      >
        {en ? "Delete customer data" : "Xóa dữ liệu khách hàng"}
      </button>
    </Card>
  );
}

export default function CustomersTab({ shop, lang = "en" }: { shop: ShopSummary; lang?: Lang }) {
  const en = lang === "en";
  const money = (n: number | null | undefined) => formatMoney(n, shop.currency || "VND", lang);
  const [view, setView] = useState<"followups" | "list">("followups");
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

  const tabs = (
    <div className="crm-views" role="group" aria-label={en ? "Customer views" : "Cách xem khách"}>
      {([["followups", en ? "To message" : "Cần nhắn"], ["list", en ? "All customers" : "Danh sách khách"]] as const).map(([key, label]) => (
        <button key={key} type="button" aria-pressed={view === key} className={`shop-chip ${view === key ? "crm-chip-on" : ""}`} onClick={() => setView(key)}>{label}</button>
      ))}
    </div>
  );
  if (view === "followups") {
    return (
      <div className="shop-stack">
        {tabs}
        <FollowupsCard shop={shop} lang={lang} onOpen={(id) => { setSegment(""); setQ(""); setQuery(""); setSel(id); setView("list"); }} />
      </div>
    );
  }

  return (
    <div className="shop-stack">
      {tabs}
      <Card
        title={en ? "Customers" : "Khách hàng"}
        actions={
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => downloadCsv(`/shops/${shop.id}/crm/export/customers.csv${segment ? `?segment=${segment}` : ""}`, `khach-hang-${shop.id}.csv`).catch((e) => setError(errMsg(e)))}>
            {en ? "Export CSV" : "Xuất CSV"}
          </button>
        }
      >
        <SheetImport shop={shop} lang={lang} kind="customers" onDone={reloadAll} />
        <div className="crm-toolbar">
          <form className="crm-search" onSubmit={(e) => { e.preventDefault(); setQuery(q.trim()); }}>
            <input type="search" aria-label={en ? "Search customers" : "Tìm khách hàng"} placeholder={en ? "Search by name, phone, email, or tag…" : "Tìm theo tên, SĐT, email, thẻ…"} value={q} onChange={(e) => setQ(e.target.value)} />
            <select aria-label={en ? "Sort" : "Sắp xếp"} value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="ltv">{en ? "Highest spend" : "Chi tiêu cao nhất"}</option>
              <option value="recent">{en ? "Most recent" : "Hoạt động gần nhất"}</option>
              <option value="orders">{en ? "Most orders" : "Nhiều đơn nhất"}</option>
              <option value="name">{en ? "Name A–Z" : "Tên A–Z"}</option>
            </select>
            <button className="btn btn-primary btn-sm" type="submit">{en ? "Search" : "Tìm"}</button>
          </form>
          <div className="shop-chips" role="group" aria-label={en ? "Segment" : "Phân khúc"}>
            <button type="button" aria-pressed={segment === ""} className={`shop-chip ${segment === "" ? "crm-chip-on" : ""}`} onClick={() => setSegment("")}>
              {en ? "All" : "Tất cả"}{all.data ? ` (${all.data.total})` : ""}
            </button>
            {SEGMENTS.map((s) => (
              <button key={s} type="button" aria-pressed={segment === s} className={`shop-chip ${segment === s ? "crm-chip-on" : ""}`} onClick={() => setSegment(s)}>
                {segmentLabel(s, lang)}
                {s === "inactive" && d ? ` ${d.thresholds.inactive_days}+ ${en ? "days" : "ngày"}` : ""} ({all.data?.segment_counts[s] ?? 0})
              </button>
            ))}
          </div>
          {d && (
            <p className="shop-muted">
              {en
                ? `VIP: lifetime spend from ${money(d.thresholds.vip_min)}. New: first seen in the last 30 days with at most 1 order. Inactive: bought before and no activity for ${d.thresholds.inactive_days}+ days.`
                : `VIP: tổng chi tiêu từ ${money(d.thresholds.vip_min)} · Mới: xuất hiện trong 30 ngày qua và có tối đa 1 đơn · Lâu không mua: đã từng mua, không hoạt động ${d.thresholds.inactive_days}+ ngày`}
            </p>
          )}
        </div>
        {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
        {list.error && <Notice kind="error">{list.error}</Notice>}
      </Card>

      <div className={`crm-split-view ${sel !== null ? "crm-has-sel" : ""}`}>
        <div ref={listRef}>
          {list.loading && !d && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
          {d && d.customers.length === 0 && (
            <Card>
              <p className="shop-muted">{en ? "No customers in this segment. A customer appears after they message or place an order." : "Chưa có khách nào trong phân khúc này. Khách sẽ tự xuất hiện khi họ nhắn tin hoặc chốt đơn."}</p>
            </Card>
          )}
          <ul className="crm-cards">
            {d?.customers.map((c) => (
              <li key={c.id}>
                <button type="button" className={`crm-card ${sel === c.id ? "crm-card-on" : ""}`} onClick={() => setSel(c.id)} aria-pressed={sel === c.id}>
                  <span className="crm-card-top">
                    <strong className="shop-clip">{c.display_name}</strong>
                    <span>{money(c.ltv)}</span>
                  </span>
                  <span className="crm-card-meta">
                    <span>{c.phone || (en ? "No phone" : "Chưa có SĐT")}</span>
                    {c.email && <span className="shop-clip">{c.email}</span>}
                    <span>{c.orders} {en ? "orders" : "đơn"}</span>
                    <span>{c.channels.map((ch) => channelLabel(ch, lang)).join(" · ")}</span>
                    <span>{fmtTime(c.last_activity_at, lang)}</span>
                  </span>
                  <span className="crm-tags">
                    <Segments seg={c.segments} lang={lang} />
                    {c.tags.map((t) => (
                      <Badge key={t} tone={LEAD_TAGS.includes(t) ? "ok" : "muted"}>{t}</Badge>
                    ))}
                    {c.due_reminders > 0 && <Badge tone="bad">⏰ {c.due_reminders} {en ? "reminders" : "nhắc việc"}</Badge>}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {d && d.total > d.customers.length && <p className="shop-muted">{en ? `Showing ${d.customers.length}/${d.total} customers. Search or export CSV to see the rest.` : `Hiển thị ${d.customers.length}/${d.total} khách. Dùng tìm kiếm hoặc xuất CSV để xem đầy đủ.`}</p>}
        </div>
        <div ref={detailRef} className="crm-detail-wrap">
          {sel !== null ? (
            <Detail back={() => listRef.current?.scrollIntoView({ block: "start" })} shop={shop} cid={sel} others={all.data?.customers ?? []} onChanged={reloadAll} onGone={() => { setSel(null); reloadAll(); }} lang={lang} />
          ) : (
            d && d.customers.length > 0 && <p className="shop-muted">{en ? "Select a customer to see the profile, timeline, notes, and reminders." : "Chọn một khách để xem hồ sơ, dòng thời gian, ghi chú và nhắc việc."}</p>
          )}
        </div>
      </div>
    </div>
  );
}

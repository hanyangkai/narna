import { useState } from "react";
import { channelLabel, type Followup, type FollowupList } from "./crmApi";
import { api, fmtTime, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";

const REASON: Record<Followup["reason"], { vi: string; en: string; tone: "ok" | "warn" | "bad" | "info" | "muted" }> = {
  waiting: { vi: "Đang chờ shop trả lời", en: "Waiting for your reply", tone: "bad" },
  draft: { vi: "Đặt dở, chưa xong đơn", en: "Unfinished order", tone: "warn" },
  asked: { vi: "Hỏi rồi chưa mua", en: "Asked, not bought", tone: "info" },
  unpaid: { vi: "Chưa thanh toán", en: "Unpaid", tone: "bad" },
  aftercare: { vi: "Hỏi thăm sau khi nhận hàng", en: "Check in after delivery", tone: "ok" },
  rebuy: { vi: "Có thể cần mua lại", en: "May need to buy again", tone: "muted" },
};

function Row({ shop, row, lang, onDone, onOpen }: { shop: ShopSummary; row: Followup; lang: Lang; onDone: (sent: boolean) => void; onOpen: (id: number) => void }) {
  const en = lang === "en";
  const [text, setText] = useState(row.suggested_text);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const base = `/shops/${shop.id}/crm/followups`;
  const body = { customer_id: row.customer_id, key: row.key };
  const run = async (fn: () => Promise<unknown>, sent: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onDone(sent);
    } catch (e) {
      setError(errMsg(e));
      setBusy(false);
    }
  };
  const reason = REASON[row.reason];

  return (
    <li className="crm-fu">
      <div className="crm-card-top">
        <button type="button" className="shop-link" onClick={() => onOpen(row.customer_id)}><strong>{row.name}</strong></button>
        <Badge tone={reason.tone}>{en ? reason.en : reason.vi}</Badge>
      </div>
      <p className="crm-card-meta">
        {row.channel && <span>{channelLabel(row.channel, lang)}</span>}
        {row.last_customer_at && <span>{en ? "Last wrote" : "Nhắn lần cuối"} {fmtTime(row.last_customer_at, lang)}</span>}
        {row.asked.length > 0 && <span>{en ? "Asked about" : "Hỏi"}: {row.asked.join(", ")}</span>}
        {row.order && <span>{en ? "Order" : "Đơn"} {fmtTime(row.order.created_at, lang)}{row.order.items ? `: ${row.order.items}` : ""}</span>}
      </p>
      {row.last_customer_message && <p className="crm-fu-quote">“{row.last_customer_message}”</p>}
      <textarea rows={3} aria-label={`${en ? "Message to" : "Tin nhắn cho"} ${row.name}`} placeholder={en ? "Write your reply…" : "Viết câu trả lời…"} value={text} onChange={(e) => { setText(e.target.value); setCopied(false); }} />
      {row.reason === "rebuy" && <p className="shop-muted">{en ? "This is a sales message: only send it to customers who agreed to receive them." : "Đây là tin mời mua hàng, chỉ gửi cho khách đã đồng ý nhận tin."}</p>}
      {!row.send.allowed && <p className="shop-muted">{en ? "This customer cannot be messaged from here right now (messaging window closed or channel not connected)." : `${row.send.why}.`} {row.phone ? (en ? "You can call, or copy the text." : "Anh/chị có thể gọi, hoặc chép tin để gửi cách khác.") : ""}</p>}
      {row.send.allowed && row.send.until && <p className="shop-muted">{en ? "Can be sent until" : "Gửi được đến"} {fmtTime(row.send.until, lang)}</p>}
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="crm-row">
        {row.send.allowed && (
          <button type="button" className="btn btn-primary btn-sm" disabled={busy || !text.trim()} onClick={() => run(() => api(`${base}/send`, { method: "POST", json: { ...body, text } }), true)}>
            {busy ? (en ? "Sending…" : "Đang gửi…") : en ? "Send" : "Gửi tin"}
          </button>
        )}
        {!row.send.allowed && row.phone && <a className="btn btn-primary btn-sm" href={`tel:${row.phone}`}>{en ? "Call" : "Gọi"} {row.phone}</a>}
        {!row.send.allowed && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={!text.trim()} onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true), (e) => setError(errMsg(e)))}>
            {copied ? (en ? "Copied" : "Đã chép") : en ? "Copy text" : "Chép tin"}
          </button>
        )}
        <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => run(() => api(`${base}/done`, { method: "POST", json: body }), false)}>
          {row.send.allowed ? (en ? "Skip" : "Bỏ qua") : en ? "Done" : "Đã xong"}
        </button>
      </div>
    </li>
  );
}

export default function FollowupsCard({ shop, lang, onOpen }: { shop: ShopSummary; lang: Lang; onOpen: (id: number) => void }) {
  const en = lang === "en";
  const list = useAsync(() => api<FollowupList>(`/shops/${shop.id}/crm/followups`), [shop.id]);
  const [sent, setSent] = useState(false);
  const d = list.data;
  const reasons = d ? (Object.keys(REASON) as Followup["reason"][]).filter((r) => d.counts[r] > 0) : [];

  return (
    <Card title={`${en ? "To message" : "Cần nhắn"}${d ? ` (${d.total})` : ""}`} actions={<button type="button" className="btn btn-secondary btn-sm" onClick={list.reload}>{en ? "Refresh" : "Tải lại"}</button>}>
      <p className="shop-muted">
        {en
          ? `Picked from your chats and orders. Nothing is sent until you press Send. To leave someone alone, add the tag “${d?.no_contact_tag ?? "Không nhắn"}”.`
          : `Lấy từ tin nhắn và đơn hàng của shop. Chỉ gửi khi anh/chị bấm Gửi tin. Khách nào không muốn nhận tin thì gắn thẻ “${d?.no_contact_tag ?? "Không nhắn"}”.`}
      </p>
      {sent && <Notice kind="ok" onClose={() => setSent(false)}>{en ? "Message sent." : "Đã gửi tin."}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {!d && list.loading && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
      {d && d.total === 0 && <p className="shop-muted">{en ? "No one to message right now. Customers who asked without buying, have not paid, or may need to reorder will show up here." : "Hiện chưa có ai cần nhắn. Khách hỏi mà chưa mua, chưa thanh toán hoặc sắp cần mua lại sẽ hiện ở đây."}</p>}
      {reasons.length > 1 && d && <div className="crm-tags">{reasons.map((r) => <Badge key={r} tone={REASON[r].tone}>{en ? REASON[r].en : REASON[r].vi}: {d.counts[r]}</Badge>)}</div>}
      <ul className="crm-cards">
        {d?.followups.map((row) => (
          <Row key={`${row.customer_id}-${row.key}`} shop={shop} row={row} lang={lang} onOpen={onOpen} onDone={(ok) => { setSent(ok); list.reload(); }} />
        ))}
      </ul>
      {d && d.total > d.followups.length && <p className="shop-muted">{en ? `Showing ${d.followups.length} of ${d.total}.` : `Đang hiện ${d.followups.length} trên ${d.total} khách.`}</p>}
    </Card>
  );
}

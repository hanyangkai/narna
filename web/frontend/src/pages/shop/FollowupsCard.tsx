import { useState } from "react";
import { channelLabel, chunks, timeLeft, type Followup, type FollowupList, type FollowupResult, type FollowupSent, type FollowupSettings } from "./crmApi";
import { api, fmtTime, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";

const PER_REQUEST = 10; // sent one after another by the server, so a request stays short

const REASON: Record<Followup["reason"], { vi: string; en: string; tone: "ok" | "warn" | "bad" | "info" | "muted" }> = {
  waiting: { vi: "Đang chờ shop trả lời", en: "Waiting for your reply", tone: "bad" },
  draft: { vi: "Đặt dở, chưa xong đơn", en: "Unfinished order", tone: "warn" },
  asked: { vi: "Hỏi rồi chưa mua", en: "Asked, not bought", tone: "info" },
  unpaid: { vi: "Chưa thanh toán", en: "Unpaid", tone: "bad" },
  aftercare: { vi: "Hỏi thăm sau khi nhận hàng", en: "Check in after delivery", tone: "ok" },
  rebuy: { vi: "Có thể cần mua lại", en: "May need to buy again", tone: "muted" },
};

const STATUS: Record<FollowupSent["status"], { vi: string; en: string; tone: "ok" | "bad" | "info" | "muted" }> = {
  sent: { vi: "Đã gửi", en: "Sent", tone: "ok" },
  failed: { vi: "Lỗi", en: "Failed", tone: "bad" },
  skipped: { vi: "Không gửi", en: "Not sent", tone: "muted" },
  sending: { vi: "Đang gửi", en: "Sending", tone: "info" },
  unknown: { vi: "Không rõ", en: "Unknown", tone: "bad" },
};

const idOf = (row: { customer_id: number; key: string }) => `${row.customer_id}-${row.key}`;

type RowProps = {
  shop: ShopSummary; row: Followup; lang: Lang; text: string; picked: boolean; locked: boolean;
  onText: (text: string) => void; onPick: (on: boolean) => void; onSend: () => void; onDone: () => void; onOpen: (id: number) => void;
};

function Row({ shop, row, lang, text, picked, locked, onText, onPick, onSend, onDone, onOpen }: RowProps) {
  const en = lang === "en";
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { allowed, until, why, capped } = row.send;
  const done = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/shops/${shop.id}/crm/followups/done`, { method: "POST", json: { customer_id: row.customer_id, key: row.key } });
      onDone();
    } catch (e) {
      setError(errMsg(e));
    }
    setBusy(false);
  };

  return (
    <li className="crm-fu">
      <div className="crm-card-top">
        <span className="crm-fu-pick">
          {allowed && <input type="checkbox" checked={picked} disabled={locked || !text.trim()} aria-label={`${en ? "Select" : "Chọn"} ${row.name}`} onChange={(e) => onPick(e.target.checked)} />}
          <button type="button" className="shop-link" onClick={() => onOpen(row.customer_id)}><strong>{row.name}</strong></button>
        </span>
        {until && <Badge tone={Date.parse(until) - Date.now() < 3 * 3600_000 ? "warn" : "info"}>{timeLeft(until, Date.now(), lang)}</Badge>}
      </div>
      <p className="crm-card-meta">
        {row.channel && <span>{channelLabel(row.channel, lang)}</span>}
        {row.last_customer_at && <span>{en ? "Last wrote" : "Nhắn lần cuối"} {fmtTime(row.last_customer_at, lang)}</span>}
        {row.asked.length > 0 && <span>{en ? "Asked about" : "Hỏi"}: {row.asked.join(", ")}</span>}
        {row.order && <span>{en ? "Order" : "Đơn"} {fmtTime(row.order.created_at, lang)}{row.order.items ? `: ${row.order.items}` : ""}</span>}
      </p>
      {row.last_customer_message && <p className="crm-fu-quote">“{row.last_customer_message}”</p>}
      <textarea rows={3} aria-label={`${en ? "Message to" : "Tin nhắn cho"} ${row.name}`} placeholder={en ? "Write your reply…" : "Viết câu trả lời…"} value={text} disabled={locked} onChange={(e) => { onText(e.target.value); setCopied(false); }} />
      {row.reason === "rebuy" && <p className="shop-muted">{en ? "This is a sales message: only send it to customers who agreed to receive them." : "Đây là tin mời mua hàng, chỉ gửi cho khách đã đồng ý nhận tin."}</p>}
      {capped && <p className="shop-muted">{en ? "Already messaged in the last 24 hours. Each customer gets at most one follow-up a day." : "Khách này vừa được nhắn trong 24 giờ qua. Mỗi khách chỉ nhận tối đa 1 tin nhắn lại mỗi ngày."}</p>}
      {!allowed && !capped && <p className="shop-muted">{en ? "This customer cannot be messaged from here right now (messaging window closed or channel not connected)." : `${why}.`} {row.phone ? (en ? "You can call, or copy the text." : "Anh/chị có thể gọi, hoặc chép tin để gửi cách khác.") : ""}</p>}
      {row.auto_at && <p className="shop-muted">{en ? "Will be sent automatically at" : "Sẽ tự gửi lúc"} {fmtTime(row.auto_at, lang)}. {en ? "Press Skip to stop it." : "Bấm Bỏ qua nếu không muốn gửi."}</p>}
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="crm-row">
        {allowed && <button type="button" className="btn btn-primary btn-sm" disabled={locked || busy || !text.trim()} onClick={onSend}>{en ? "Send" : "Gửi tin"}</button>}
        {!allowed && !capped && row.phone && <a className="btn btn-primary btn-sm" href={`tel:${row.phone}`}>{en ? "Call" : "Gọi"} {row.phone}</a>}
        {!allowed && !capped && (
          <button type="button" className="btn btn-secondary btn-sm" disabled={!text.trim()} onClick={() => navigator.clipboard.writeText(text).then(() => setCopied(true), (e) => setError(errMsg(e)))}>
            {copied ? (en ? "Copied" : "Đã chép") : en ? "Copy text" : "Chép tin"}
          </button>
        )}
        <button type="button" className="btn btn-secondary btn-sm" disabled={locked || busy} onClick={done}>
          {allowed || capped ? (en ? "Skip" : "Bỏ qua") : en ? "Done" : "Đã xong"}
        </button>
      </div>
    </li>
  );
}

function AutoSwitch({ shop, lang, onChange }: { shop: ShopSummary; lang: Lang; onChange: () => void }) {
  const en = lang === "en";
  const url = `/shops/${shop.id}/crm/followup-settings`;
  const conf = useAsync(() => api<FollowupSettings>(url), [shop.id]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!conf.data) return conf.error ? <Notice kind="error">{conf.error}</Notice> : null;
  const set = async (on: boolean) => {
    setBusy(true);
    setError(null);
    try {
      await api(url, { method: "PUT", json: { auto_on: on } });
      conf.reload();
      onChange();
    } catch (e) {
      setError(errMsg(e));
    }
    setBusy(false);
  };
  return (
    <div className="crm-fu-auto">
      <label className="shop-check">
        <input type="checkbox" checked={conf.data.auto_on} disabled={busy || conf.loading} onChange={(e) => set(e.target.checked)} />
        <strong>{en ? "Follow up automatically" : "Tự động nhắn lại khách im lặng"}</strong>
      </label>
      <p className="shop-muted">
        {en
          ? "Only for unfinished orders and customers who asked without buying, from now on. One message per chat, 08:00 to 21:00, while the free messaging window is open (24 hours, Zalo 48). Each one uses one AI reply."
          : "Chỉ cho khách đặt dở hoặc hỏi rồi chưa mua, tính từ lúc bật. Mỗi cuộc trò chuyện 1 tin, từ 8 giờ đến 21 giờ, khi còn trong thời hạn nhắn tin miễn phí (24 giờ, Zalo 48 giờ). Mỗi tin tính 1 lượt trả lời AI."}
      </p>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
    </div>
  );
}

function SentList({ rows, lang }: { rows: FollowupSent[]; lang: Lang }) {
  const en = lang === "en";
  if (!rows.length) return null;
  return (
    <section className="crm-fu-group">
      <h4>{en ? "Recent results" : "Kết quả gần đây"}</h4>
      <ul className="crm-cards">
        {rows.map((h) => (
          <li key={h.id} className="crm-fu">
            <div className="crm-card-top"><strong>{h.name}</strong><Badge tone={STATUS[h.status].tone}>{en ? STATUS[h.status].en : STATUS[h.status].vi}</Badge></div>
            <p className="crm-card-meta">
              <span>{fmtTime(h.at, lang)}</span>
              <span>{en ? REASON[h.reason].en : REASON[h.reason].vi}</span>
              <span>{h.mode === "auto" ? (en ? "Automatic" : "Tự động") : en ? "By hand" : "Gửi tay"}{h.approved_by ? ` (${h.mode === "auto" ? (en ? "turned on by" : "bật bởi") : en ? "approved by" : "duyệt bởi"} ${h.approved_by})` : ""}</span>
            </p>
            {h.text && <p className="crm-fu-quote">{h.text}</p>}
            {h.detail && <p className="shop-muted">{h.detail}</p>}
          </li>
        ))}
      </ul>
    </section>
  );
}

export default function FollowupsCard({ shop, lang, onOpen }: { shop: ShopSummary; lang: Lang; onOpen: (id: number) => void }) {
  const en = lang === "en";
  const base = `/shops/${shop.id}/crm/followups`;
  const list = useAsync(() => api<FollowupList>(`${base}?limit=200`), [shop.id]);
  const history = useAsync(() => api<{ history: FollowupSent[] }>(`${base}/history`), [shop.id]);
  const [texts, setTexts] = useState<Record<string, string>>({});
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [progress, setProgress] = useState<string | null>(null);
  const [outcome, setOutcome] = useState<{ name: string; status: FollowupResult["status"]; detail: string }[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const d = list.data;
  const all = d?.followups ?? [];
  const textOf = (row: Followup) => texts[idOf(row)] ?? row.suggested_text;
  const ready = (row: Followup) => row.send.allowed && textOf(row).trim() !== "";
  const chosen = all.filter((row) => picked.has(idOf(row)) && ready(row));
  const groups = (Object.keys(REASON) as Followup["reason"][]).map((reason) => ({ reason, rows: all.filter((r) => r.reason === reason) })).filter((g) => g.rows.length > 0);
  const reload = () => { list.reload(); history.reload(); };
  const pick = (rows: Followup[], on: boolean) => setPicked((old) => {
    const next = new Set(old);
    rows.forEach((r) => (on ? next.add(idOf(r)) : next.delete(idOf(r))));
    return next;
  });

  const send = async (rows: Followup[]) => {
    const results: { name: string; status: FollowupResult["status"]; detail: string }[] = [];
    setError(null);
    setOutcome(null);
    try {
      for (const part of chunks(rows, PER_REQUEST)) {
        setProgress(en ? `Sending ${results.length + 1} of ${rows.length}…` : `Đang gửi ${results.length + 1}/${rows.length}…`);
        const out = await api<{ results: FollowupResult[] }>(`${base}/send-batch`, { method: "POST", json: { items: part.map((r) => ({ customer_id: r.customer_id, key: r.key, text: textOf(r) })) } });
        out.results.forEach((r, i) => results.push({ name: part[i].name, status: r.status, detail: r.detail }));
        pick(part, false);
      }
    } catch (e) {
      setError(errMsg(e));
    }
    if (results.length) setOutcome(results);
    setProgress(null);
    reload();
  };
  const problems = outcome?.filter((r) => r.status !== "sent") ?? [];

  return (
    <Card title={`${en ? "To message" : "Cần nhắn"}${d ? ` (${d.total})` : ""}`} actions={<button type="button" className="btn btn-secondary btn-sm" disabled={progress !== null} onClick={reload}>{en ? "Refresh" : "Tải lại"}</button>}>
      <p className="shop-muted">
        {en
          ? `Picked from your chats and orders. Edit the text, tick the customers and press Send once. To leave someone alone, add the tag “${d?.no_contact_tag ?? "Không nhắn"}”.`
          : `Lấy từ tin nhắn và đơn hàng của shop. Anh/chị sửa tin, chọn khách rồi bấm gửi một lần. Khách nào không muốn nhận tin thì gắn thẻ “${d?.no_contact_tag ?? "Không nhắn"}”.`}
      </p>
      <AutoSwitch shop={shop} lang={lang} onChange={reload} />
      {outcome && (
        <Notice kind={problems.length ? "info" : "ok"} onClose={() => setOutcome(null)}>
          {en ? `Sent ${outcome.length - problems.length} of ${outcome.length}.` : `Đã gửi ${outcome.length - problems.length}/${outcome.length} tin.`}
          {problems.length > 0 && <ul className="crm-fu-results">{problems.map((r, i) => <li key={i}>{r.name}: {r.detail}</li>)}</ul>}
        </Notice>
      )}
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {!d && list.loading && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
      {d && d.total === 0 && <p className="shop-muted">{en ? "No one to message right now. Customers who asked without buying, have not paid, or may need to reorder will show up here." : "Hiện chưa có ai cần nhắn. Khách hỏi mà chưa mua, chưa thanh toán hoặc sắp cần mua lại sẽ hiện ở đây."}</p>}
      {groups.map(({ reason, rows }) => {
        // Sales invitations are picked one by one, never all at once.
        const open = reason === "rebuy" ? [] : rows.filter(ready);
        const allPicked = open.length > 0 && open.every((r) => picked.has(idOf(r)));
        return (
          <section key={reason} className="crm-fu-group">
            <div className="crm-card-top">
              <h4><Badge tone={REASON[reason].tone}>{en ? REASON[reason].en : REASON[reason].vi}</Badge> {d?.counts[reason]}</h4>
              {open.length > 1 && <button type="button" className="btn btn-secondary btn-sm" disabled={progress !== null} onClick={() => pick(open, !allPicked)}>{allPicked ? (en ? "Clear" : "Bỏ chọn") : en ? `Select ${open.length}` : `Chọn ${open.length} khách gửi được`}</button>}
            </div>
            <ul className="crm-cards">
              {rows.map((row) => (
                <Row key={idOf(row)} shop={shop} row={row} lang={lang} text={textOf(row)} picked={picked.has(idOf(row))} locked={progress !== null}
                  onText={(text) => setTexts((old) => ({ ...old, [idOf(row)]: text }))} onPick={(on) => pick([row], on)} onSend={() => send([row])} onDone={reload} onOpen={onOpen} />
              ))}
            </ul>
          </section>
        );
      })}
      {d && d.total > all.length && <p className="shop-muted">{en ? `Showing ${all.length} of ${d.total}.` : `Đang hiện ${all.length} trên ${d.total} khách.`}</p>}
      {(chosen.length > 0 || progress) && (
        <div className="crm-fu-bar">
          <button type="button" className="btn btn-primary" disabled={progress !== null} onClick={() => send(chosen)}>{progress ?? (en ? `Send ${chosen.length} selected` : `Gửi ${chosen.length} tin đã chọn`)}</button>
          {!progress && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setPicked(new Set())}>{en ? "Clear" : "Bỏ chọn"}</button>}
        </div>
      )}
      <SentList rows={history.data?.history ?? []} lang={lang} />
    </Card>
  );
}

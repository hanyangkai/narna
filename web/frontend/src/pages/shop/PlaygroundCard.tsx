import { useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Card, errMsg, Notice, type Lang } from "./ui";

export default function PlaygroundCard({ shop, lang, pagePk = null, pageName = "" }: { shop: ShopSummary; lang: Lang; pagePk?: number | null; pageName?: string }) {
  const en = lang === "en";
  const [log, setLog] = useState<{ who: "me" | "bot"; text: string; meta?: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async () => {
    const m = text.trim();
    if (!m) return;
    setText("");
    setBusy(true);
    setLog((l) => [...l, { who: "me", text: m }]);
    try {
      const r = await api<{ status: string; reason: string; replies: string[]; order_id: number | null }>(`/shops/${shop.id}/playground`, { method: "POST", json: { message: m, page_pk: pagePk } });
      const meta = r.status === "handoff" ? (en ? `Handed to staff (${r.reason})` : `Chuyển nhân viên (${r.reason})`) : r.status === "paused" ? (en ? "Bot is paused" : "Bot đang tạm dừng") : r.order_id ? (en ? `Created order #${r.order_id}` : `Đã tạo đơn #${r.order_id}`) : undefined;
      setLog((l) => [...l, ...(r.replies.length ? r.replies : [en ? "(bot did not reply)" : "(bot không trả lời)"]).map((t) => ({ who: "bot" as const, text: t, meta }))]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={en ? "Try the bot as a customer" : "Thử bot như một khách hàng"}
      actions={
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => api(`/shops/${shop.id}/playground${pagePk === null ? "" : `?page_pk=${pagePk}`}`, { method: "DELETE" }).then(() => setLog([])).catch((e) => setError(errMsg(e)))}
        >
          {en ? "Reset" : "Làm mới"}
        </button>
      }
    >
      <p className="shop-muted">{pageName && (en ? `Answers as ${pageName}, from the saved profile. ` : `Trả lời với tư cách ${pageName}, theo hồ sơ đã lưu. `)}
        {en ? "Test messages are not sent to Facebook." : "Tin nhắn thử không gửi lên Facebook."}</p>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-thread-log">
        {log.map((m, i) => (
          <div key={i} className={`shop-bubble shop-bubble-${m.who === "me" ? "owner" : "nana"}`}>
            <div className="shop-pre">{m.text}</div>
            {m.meta && <small>{m.meta}</small>}
          </div>
        ))}
      </div>
      <form
        className="shop-chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={en ? "Ask as a customer: “how much is this?”" : "Nhắn như khách: «giá bao nhiêu vậy?»"} aria-label={en ? "Test message" : "Tin nhắn thử"} />
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()}>
          {en ? "Send" : "Gửi"}
        </button>
      </form>
    </Card>
  );
}

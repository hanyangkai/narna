import { useEffect, useRef, useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { errMsg, Notice } from "./ui";

type Msg = { role: "owner" | "nana"; text: string };

const SUGGESTIONS = [
  "Tóm tắt đơn hôm nay",
  "Hội thoại nào cần người xử lý?",
  "Soạn bài đăng giới thiệu shop",
  "Hiệu quả quảng cáo 7 ngày qua",
  "Hạn mức AI phiên này và tuần này còn bao nhiêu?",
];

export default function AssistantTab({ shop, lang = "en", examples, intro, onDone }: {
  shop: ShopSummary;
  lang?: "vi" | "en";
  examples?: string[];
  intro?: string;
  onDone?: () => void;
}) {
  const en = lang === "en";
  const suggestions = examples ?? (en
    ? ["Summarize today's orders", "Which conversations need a person?", "Draft a post introducing the shop", "Ad results for the last 7 days", "How much AI usage is left this session and this week?"]
    : SUGGESTIONS);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    api<{ messages: Msg[] }>(`/shops/${shop.id}/assistant/history`)
      .then((r) => setMsgs(r.messages))
      .catch((e) => setError(errMsg(e)));
  }, [shop.id]);

  useEffect(() => {
    const el = logRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [msgs.length]);

  const send = async (message: string) => {
    const m = message.trim();
    if (!m || busy) return;
    setBusy(true);
    setError(null);
    setText("");
    setMsgs((x) => [...x, { role: "owner", text: m }]);
    try {
      const out = await api<{ reply: string; action: string; data?: { say?: string[] } }>(`/shops/${shop.id}/assistant/chat`, { method: "POST", json: { message: m } });
      setMsgs((x) => [...x, { role: "nana", text: out.reply }]);
      setConfirm(out.data?.say ?? []);
      onDone?.();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shop-chat">
      <div className="shop-chat-log" aria-live="polite" ref={logRef}>
        {msgs.length === 0 && (
          <div className="shop-chat-empty">
            <h3>{en ? "Hello, I am Nana" : "Xin chào! Mình là Nana 👋"}</h3>
            <p>{intro ?? (en ? "I help you run the shop: orders, post drafts, ad numbers, prices, and FAQs." : "Mình giúp bạn quản lý shop: xem đơn, soạn bài đăng, đọc số liệu quảng cáo, cập nhật giá và FAQ.")}</p>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`shop-bubble shop-bubble-${m.role}`}>
            {m.text}
          </div>
        ))}
        {busy && <div className="shop-bubble shop-bubble-nana shop-typing">{en ? "Nana is answering…" : "Nana đang trả lời…"}</div>}
      </div>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-chips">
        {(confirm.length ? confirm : suggestions).map((s) => (
          <button key={s} type="button" className="shop-chip" onClick={() => send(s)} disabled={busy}>
            {s}
          </button>
        ))}
      </div>
      <form
        className="shop-chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          send(text);
        }}
      >
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={en ? "Ask Nana about your shop…" : "Hỏi Nana về shop của bạn…"} aria-label={en ? "Message for Nana" : "Tin nhắn cho Nana"} maxLength={2000} />
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()}>
          {en ? "Send" : "Gửi"}
        </button>
      </form>
    </div>
  );
}

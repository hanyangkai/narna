import { useState } from "react";
import { api, type Knowledge, type PageProfile, type ShopSummary } from "./shopApi";
import { Card, errMsg, Notice, useAsync, type Lang } from "./ui";

export type ShopSetup = {
  missing: { key: string; vi: string; en: string }[];
  questions: { text: string; count: number; conversation_id: number }[];
  pages: { id: number; name: string; profile: PageProfile }[];
};
type Draft = { knowledge: Knowledge; added: { fields: string[]; products: number; faq: number } };
type Source = "page" | "website" | "text";

/** Top of the knowledge form: what Nana lacks, a draft from the shop's own words, and questions to answer. */
export default function SetupCard({ shop, lang, knowledge, savedCount, onDraft, pagePk = null }: {
  shop: ShopSummary;
  lang: Lang;
  knowledge: Knowledge;
  savedCount: number;
  onDraft: (k: Knowledge) => void;
  /** Set when the form is one Page's own profile, not the shop's. */
  pagePk?: number | null;
}) {
  const en = lang === "en";
  const setup = useAsync(() => api<ShopSetup>(`/shops/${shop.id}/setup${pagePk === null ? "" : `?page_pk=${pagePk}`}`), [shop.id, savedCount, pagePk]);
  const [picked, setPicked] = useState<Source | null>(null);
  const [page, setPage] = useState<number | null>(null);
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "info" | "error"; text: string } | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});

  const pages = (setup.data?.pages ?? []).filter((p) => pagePk === null || p.id === pagePk);
  const source: Source = picked ?? (pages.length ? "page" : "text");
  const ready = source === "page" ? pages.length > 0 : source === "website" ? Boolean((url || knowledge.website).trim()) : Boolean(text.trim());

  const draft = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const out = await api<Draft>(`/shops/${shop.id}/setup/draft`, {
        method: "POST",
        json: { source, page: page ?? pages[0]?.id ?? null, url: url || knowledge.website, text, knowledge },
      });
      const { fields, products, faq } = out.added;
      if (fields.length + products + faq === 0) {
        setMsg({ kind: "info", text: en ? "Nothing new found there. Try another source, or paste your price list." : "Không tìm thấy thông tin mới ở đây. Bạn thử nguồn khác, hoặc dán bảng giá." });
        return;
      }
      onDraft(out.knowledge);
      setMsg({
        kind: "ok",
        text: en
          ? `Filled in ${fields.length} details, ${products} products and ${faq} answers below. Check the prices, then press Save. Nana does not use them until you save.`
          : `Đã điền ${fields.length} thông tin, ${products} sản phẩm và ${faq} câu trả lời ở bên dưới. Bạn kiểm tra lại giá rồi bấm Lưu. Nana chỉ dùng sau khi bạn lưu.`,
      });
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const addAnswer = (q: string) => {
    const a = (answers[q] || "").trim();
    if (!a) return;
    onDraft({ ...knowledge, faq: [...knowledge.faq, { q, a }] });
    setAnswers((old) => ({ ...old, [q]: "" }));
  };

  if (!setup.data) return setup.error ? <Notice kind="error">{setup.error}</Notice> : null;
  const { missing } = setup.data;
  const questions = setup.data.questions.filter((item) => !knowledge.faq.some((f) => f.q === item.text));

  return (
    <>
      <Card title={missing.length ? (en ? "Nana still needs" : "Nana còn thiếu") : (en ? "Nana has the basics" : "Nana đã có đủ thông tin cơ bản")}>
        {missing.length > 0 && (
          <>
            <p className="shop-muted">{en ? "Nana hands these questions to staff until you fill them in." : "Khách hỏi các mục này thì Nana sẽ chuyển cho nhân viên."}</p>
            <ul className="shop-setup-missing">{missing.map((m) => <li key={m.key}>{en ? m.en : m.vi}</li>)}</ul>
          </>
        )}
        <h4>{en ? "Let Nana fill it in for you" : "Để Nana soạn giúp"}</h4>
        <div className="shop-form-row">
          <label className="shop-field">
            <span className="shop-field-label">{en ? "Read from" : "Đọc từ"}</span>
            <select value={source} onChange={(e) => setPicked(e.target.value as Source)}>
              {pages.length > 0 && <option value="page">{en ? "Your Facebook Page" : "Page Facebook của shop"}</option>}
              <option value="website">{en ? "Your website" : "Trang web của shop"}</option>
              <option value="text">{en ? "Text you paste" : "Nội dung bạn dán vào"}</option>
            </select>
          </label>
          {source === "page" && pages.length > 1 && (
            <label className="shop-field">
              <span className="shop-field-label">Page</span>
              <select value={page ?? pages[0].id} onChange={(e) => setPage(Number(e.target.value))}>
                {pages.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </label>
          )}
          {source === "website" && (
            <label className="shop-field">
              <span className="shop-field-label">{en ? "Page address" : "Địa chỉ trang"}</span>
              <input value={url || knowledge.website} onChange={(e) => setUrl(e.target.value)} placeholder="https://…" />
            </label>
          )}
        </div>
        {source === "text" && (
          <label className="shop-field">
            <span className="shop-field-label">{en ? "Price list, policies, introduction" : "Bảng giá, chính sách, giới thiệu shop"}</span>
            <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder={en ? "T-shirt 149,000đ. Shipping 30,000đ, 2 to 4 days…" : "Áo thun cotton 149.000đ. Phí ship 30.000đ, giao 2-4 ngày…"} />
          </label>
        )}
        {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
        <button type="button" className="btn btn-primary" disabled={busy || !ready} onClick={() => void draft()}>
          {busy ? (en ? "Reading…" : "Đang đọc…") : en ? "Fill in the form" : "Soạn thông tin"}
        </button>
      </Card>

      {questions.length > 0 && (
        <Card title={en ? "Customers asked, Nana could not answer" : "Khách đã hỏi, Nana chưa trả lời được"}>
          <p className="shop-muted">{en ? "Write an answer and save. Nana replies by itself next time." : "Bạn viết câu trả lời rồi bấm Lưu. Lần sau Nana tự trả lời."}</p>
          {questions.map((item) => (
            <div key={item.text} className="shop-setup-question">
              <strong>{item.text}{item.count > 1 ? (en ? ` (asked ${item.count} times)` : ` (${item.count} lần)`) : ""}</strong>
              <div className="shop-form-row">
                <input aria-label={en ? `Answer: ${item.text}` : `Trả lời: ${item.text}`} placeholder={en ? "Your answer" : "Câu trả lời của shop"} value={answers[item.text] || ""} onChange={(e) => setAnswers((old) => ({ ...old, [item.text]: e.target.value }))} />
                <button type="button" className="btn btn-secondary" disabled={!(answers[item.text] || "").trim()} onClick={() => addAnswer(item.text)}>{en ? "Add to FAQ" : "Thêm vào FAQ"}</button>
              </div>
            </div>
          ))}
        </Card>
      )}
    </>
  );
}

/** One line on the home page while Nana cannot answer the common questions yet. */
export function SetupNudge({ shop, lang, goto }: { shop: ShopSummary; lang: Lang; goto: (tab: string) => void }) {
  const en = lang === "en";
  const setup = useAsync(() => api<ShopSetup>(`/shops/${shop.id}/setup`), [shop.id]);
  const missing = setup.data?.missing ?? [];
  const asked = setup.data?.questions.length ?? 0;
  const waiting = (setup.data?.pages ?? []).filter((p) => p.profile.source !== "own" && (p.profile.source === "none" || p.profile.has_draft));
  if (!missing.length && !asked && !waiting.length) return null;
  const names = missing.slice(0, 3).map((m) => (en ? m.en : m.vi).toLowerCase()).join(", ");
  return (
    <Card title={en ? "Teach Nana so it can answer customers" : "Dạy Nana để tự trả lời khách"}>
      {missing.length > 0 && <p>{en ? `Still missing: ${names}.` : `Còn thiếu: ${names}.`}</p>}
      {waiting.length > 0 && <p>{en ? `Check the profile of: ${waiting.map((p) => p.name).join(", ")}. Nana uses it once you confirm.` : `Page chờ bạn duyệt hồ sơ: ${waiting.map((p) => p.name).join(", ")}. Bạn xác nhận thì Nana mới dùng.`}</p>}
      {asked > 0 && <p>{en ? `${asked} customer questions had no answer.` : `${asked} câu khách hỏi mà Nana chưa trả lời được.`}</p>}
      <button type="button" className="btn btn-primary" onClick={() => goto("knowledge")}>{en ? "Fill in now" : "Bổ sung ngay"}</button>
    </Card>
  );
}

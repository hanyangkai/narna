import { useEffect, useState, type ReactNode } from "react";
import { minutesLabel, type ButtonStyle, type CareButton, type QuickReply } from "./care";
import { PriceWarning, ReplyButtons } from "./CareButtons";
import { channelLabel } from "./crmApi";
import { api, fmtTime, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";
import "./care.css";

export type Props = { shop: ShopSummary; lang: Lang };
type Say = (vi: string, en: string) => string;
const say = (lang: Lang): Say => (vi, en) => (lang === "en" ? en : vi);

export default function CareTab({ shop, lang, tab }: Props & { tab: string }) {
  if (tab === "care-quick") return <QuickReplies shop={shop} lang={lang} />;
  if (tab === "care-appointments") return <Appointments shop={shop} lang={lang} />;
  if (tab === "care-orders") return <OrderMessages shop={shop} lang={lang} />;
  if (tab === "care-followup") return <Sequences shop={shop} lang={lang} />;
  if (tab === "care-campaigns") return <Campaigns shop={shop} lang={lang} />;
  return <Rules shop={shop} lang={lang} />;
}

/** Runs one change, shows its error or result. */
export function useAct() {
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      if (ok) setMsg({ kind: "ok", text: ok });
      return true;
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
      return false;
    } finally {
      setBusy(false);
    }
  };
  const notice = msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>;
  return { act, busy, notice, setMsg };
}

export function Check({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: ReactNode }) {
  return (
    <label className="shop-check">
      <input type="checkbox" checked={on} onChange={(e) => set(e.target.checked)} />
      <span>{children}</span>
    </label>
  );
}

const VARS_HINT = (s: Say) => s("Dùng {ten} cho tên khách, {shop} cho tên shop, [Chào|Dạ] để đổi cách nói mỗi lần.", "Use {ten} for the customer's name, {shop} for the shop, [Hi|Hello] to vary the wording.");

// ------------------------------------------------------------------------------- keyword replies
type RuleForm = {
  name: string; scope: "comment" | "message"; page_pk: number | null; post_id: string; match: "any" | "phone" | "keywords";
  mode: "exact" | "phrase" | "words"; keywords: string[]; public_text: string; dm_text: string; hide: boolean; once: boolean;
  tag: string; handoff: boolean; button_style: ButtonStyle; buttons: CareButton[]; enabled: boolean;
};
type Rule = RuleForm & { id: number; hits: number; unlisted_amounts: number[] };
type Seen = { matched: boolean; public_text: string; dm_text: string; buttons: string[]; unlisted_amounts: number[] };

const blankRule = (scope: RuleForm["scope"]): RuleForm => ({
  name: "", scope, page_pk: null, post_id: "", match: "keywords", mode: "phrase", keywords: [],
  public_text: scope === "comment" ? "Dạ shop nhắn {ten} rồi ạ, mình xem tin nhắn giúp shop nhé!" : "",
  dm_text: "", hide: false, once: true, tag: "", handoff: false, button_style: "quick", buttons: [], enabled: true,
});

function Rules({ shop, lang }: Props) {
  const s = say(lang);
  const base = `/shops/${shop.id}/care/rules`;
  const list = useAsync(() => api<{ rules: Rule[]; pages: { id: number; name: string }[] }>(base), [shop.id]);
  const [edit, setEdit] = useState<{ id: number | null; form: RuleForm } | null>(null);
  const [words, setWords] = useState("");
  const [probe, setProbe] = useState("");
  const [seen, setSeen] = useState<Seen | null>(null);
  const { act, busy, notice } = useAct();

  const open = (id: number | null, form: RuleForm) => {
    setEdit({ id, form });
    setWords(form.keywords.join(", "));
    setProbe("");
    setSeen(null);
  };
  const f = edit?.form;
  const set = (patch: Partial<RuleForm>) => { if (edit) { setEdit({ ...edit, form: { ...edit.form, ...patch } }); setSeen(null); } };
  const body = () => ({ ...f, keywords: words.split(/[,\n]/).map((w) => w.trim()).filter(Boolean) });
  const describe = (r: Rule) => r.match === "any" ? s("Mọi bình luận", "Any comment") : r.match === "phone" ? s("Bình luận có số điện thoại", "Comments with a phone number") : r.keywords.join(", ");

  return (
    <div className="shop-stack">
      {notice}
      <Card
        title={s("Trả lời theo từ khóa", "Keyword replies")}
        actions={!edit && (
          <>
            <button type="button" className="btn btn-primary btn-sm" onClick={() => open(null, blankRule("comment"))}>{s("Thêm cho bình luận", "Add for comments")}</button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => open(null, blankRule("message"))}>{s("Thêm cho tin nhắn", "Add for messages")}</button>
          </>
        )}
      >
        <p className="shop-muted">{s("Khách viết trúng từ khóa thì gửi đúng câu của anh/chị. Các câu khác Nana vẫn tự trả lời. Khách khiếu nại luôn được chuyển cho người. Câu theo từ khóa không tính vào số tin AI.", "When a customer writes one of your keywords they get your exact words. Nana answers everything else. Complaints always go to a person. Keyword replies do not use up AI messages.")}</p>
        {list.error && <Notice kind="error">{list.error}</Notice>}
        {f && edit && (
          <form className="care-form" onSubmit={(e) => { e.preventDefault(); void act(() => api(edit.id ? `${base}/${edit.id}` : base, { method: edit.id ? "PUT" : "POST", json: body() }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) { setEdit(null); list.reload(); } }); }}>
            <strong>{f.scope === "comment" ? s("Bình luận", "Comments") : s("Tin nhắn", "Messages")}</strong>
            <div className="shop-form-grid">
              {f.scope === "comment" && (
                <Field label={s("Khi nào trả lời", "When")}>
                  <select value={f.match} onChange={(e) => set({ match: e.target.value as RuleForm["match"] })}>
                    <option value="keywords">{s("Có từ khóa", "Contains a keyword")}</option>
                    <option value="phone">{s("Có số điện thoại", "Contains a phone number")}</option>
                    <option value="any">{s("Mọi bình luận", "Any comment")}</option>
                  </select>
                </Field>
              )}
              {f.match === "keywords" && (
                <Field label={s("Từ khóa", "Keywords")} hint={s("Cách nhau bằng dấu phẩy. Không cần gõ dấu.", "Separate with commas. Accents do not matter.")}>
                  <input value={words} onChange={(e) => { setWords(e.target.value); setSeen(null); }} placeholder={s("giá, bao nhiêu, ib", "price, how much")} />
                </Field>
              )}
              {f.match === "keywords" && (
                <Field label={s("Cách so", "Match")}>
                  <select value={f.mode} onChange={(e) => set({ mode: e.target.value as RuleForm["mode"] })}>
                    <option value="phrase">{s("Câu có chứa cụm từ", "Contains the phrase")}</option>
                    <option value="words">{s("Có đủ các từ, thứ tự nào cũng được", "Has all the words, any order")}</option>
                    <option value="exact">{s("Đúng y hệt", "Exactly the same")}</option>
                  </select>
                </Field>
              )}
              {(list.data?.pages.length ?? 0) > 1 && (
                <Field label="Page">
                  <select value={f.page_pk ?? ""} onChange={(e) => set({ page_pk: e.target.value ? Number(e.target.value) : null })}>
                    <option value="">{s("Tất cả Page", "All Pages")}</option>
                    {list.data?.pages.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
                  </select>
                </Field>
              )}
              {f.scope === "comment" && (
                <Field label={s("Chỉ một bài viết (tùy chọn)", "One post only (optional)")} hint={s("Dán mã bài viết. Để trống là áp dụng mọi bài.", "Paste the post ID. Empty means every post.")}>
                  <input value={f.post_id} onChange={(e) => set({ post_id: e.target.value })} />
                </Field>
              )}
              <Field label={s("Gắn thẻ cho khách (tùy chọn)", "Tag the customer (optional)")}>
                <input value={f.tag} maxLength={32} onChange={(e) => set({ tag: e.target.value })} placeholder={s("Hỏi giá", "Asked price")} />
              </Field>
            </div>
            {f.scope === "comment" && (
              <Field label={s("Trả lời công khai dưới bình luận", "Public reply under the comment")}>
                <textarea rows={2} value={f.public_text} onChange={(e) => set({ public_text: e.target.value })} />
              </Field>
            )}
            <Field label={f.scope === "comment" ? s("Tin nhắn riêng gửi khách", "Private message") : s("Tin trả lời", "Reply")} hint={VARS_HINT(s)}>
              <textarea rows={4} value={f.dm_text} onChange={(e) => set({ dm_text: e.target.value })} />
            </Field>
            {f.scope === "message" && (
              <>
                <span className="shop-field-label">{s("Nút cho khách bấm (tùy chọn, chỉ Messenger)", "Buttons (optional, Messenger only)")}</span>
                <ReplyButtons s={s} items={f.buttons} style={f.button_style} set={(buttons, button_style) => set({ buttons, button_style })} rules={(list.data?.rules ?? []).filter((r) => r.id !== edit.id)} pagePk={f.page_pk} />
              </>
            )}
            {f.scope === "comment" && <Check on={f.hide} set={(hide) => set({ hide })}>{s("Ẩn bình luận để người khác không thấy (chỉ Facebook)", "Hide the comment from others (Facebook only)")}</Check>}
            {f.scope === "comment" && <Check on={f.once} set={(once) => set({ once })}>{s("Mỗi khách chỉ trả lời một lần trên một bài", "Answer each person once per post")}</Check>}
            {f.scope === "message" && <Check on={f.handoff} set={(handoff) => set({ handoff })}>{s("Trả lời xong thì chuyển cho nhân viên", "Hand the chat to a person after this reply")}</Check>}
            <Check on={f.enabled} set={(enabled) => set({ enabled })}>{s("Đang bật", "On")}</Check>
            <div className="crm-row">
              <input aria-label={s("Câu thử", "Test sentence")} value={probe} onChange={(e) => { setProbe(e.target.value); setSeen(null); }} placeholder={s("Gõ thử một câu của khách", "Type what a customer might say")} />
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy || !probe.trim()} onClick={() => act(async () => setSeen(await api(`${base}/try`, { method: "POST", json: { rule: body(), message: probe } })))}>{s("Thử", "Test")}</button>
            </div>
            {seen && (
              <div className="care-preview">
                {!seen.matched && s("Câu này không trúng, Nana sẽ tự trả lời như thường.", "No match. Nana answers as usual.")}
                {seen.matched && seen.public_text && <p><strong>{s("Công khai", "Public")}:</strong> {seen.public_text}</p>}
                {seen.matched && seen.dm_text && <p><strong>{s("Tin riêng", "Message")}:</strong> {seen.dm_text}</p>}
                {seen.matched && seen.buttons.length > 0 && <p><strong>{s("Nút", "Buttons")}:</strong> {seen.buttons.join(" · ")}</p>}
                {seen.matched && <PriceWarning s={s} amounts={seen.unlisted_amounts} />}
              </div>
            )}
            <div className="crm-row">
              <button type="submit" className="btn btn-primary" disabled={busy}>{s("Lưu", "Save")}</button>
              <button type="button" className="btn btn-secondary" onClick={() => setEdit(null)}>{s("Hủy", "Cancel")}</button>
            </div>
          </form>
        )}
        {list.data?.rules.length === 0 && !edit && <p className="shop-muted">{s("Chưa có quy tắc nào. Ví dụ hay dùng: ẩn bình luận có số điện thoại rồi nhắn riêng cho khách.", "No rules yet. A common one: hide comments with a phone number and message the customer.")}</p>}
        <ul className="crm-cards">
          {list.data?.rules.filter((r) => r.id !== edit?.id).map((r) => (
            <li key={r.id} className="care-item">
              <div className="crm-card-top">
                <strong>{r.name}</strong>
                <Badge tone={r.enabled ? "ok" : "muted"}>{r.enabled ? s("Đang bật", "On") : s("Đang tắt", "Off")}</Badge>
              </div>
              <p className="shop-muted">{r.scope === "comment" ? s("Bình luận", "Comments") : s("Tin nhắn", "Messages")}: {describe(r)}{r.hide ? s(" · ẩn bình luận", " · hides the comment") : ""}{r.handoff ? s(" · chuyển nhân viên", " · hands over") : ""}{r.tag ? ` · ${s("thẻ", "tag")} ${r.tag}` : ""} · {s("đã trả lời", "answered")} {r.hits}</p>
              <p className="care-text">{r.dm_text || r.public_text}</p>
              {r.buttons.length > 0 && <p className="shop-muted">{s("Nút", "Buttons")}: {r.buttons.map((b) => b.title).join(" · ")}</p>}
              <PriceWarning s={s} amounts={r.unlisted_amounts} />
              <div className="crm-row">
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => act(() => api(`${base}/${r.id}`, { method: "PUT", json: { ...r, enabled: !r.enabled } })).then(list.reload)}>{r.enabled ? s("Tắt", "Turn off") : s("Bật", "Turn on")}</button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => open(r.id, r)}>{s("Sửa", "Edit")}</button>
                <Remove s={s} busy={busy} onYes={() => act(() => api(`${base}/${r.id}`, { method: "DELETE" })).then(list.reload)} />
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <LeadReply shop={shop} lang={lang} />
      <AgentMode shop={shop} lang={lang} />
    </div>
  );
}

export function Remove({ s, busy, onYes, label }: { s: Say; busy: boolean; onYes: () => void; label?: string }) {
  const [ask, setAsk] = useState(false);
  if (!ask) return <button type="button" className="shop-link" onClick={() => setAsk(true)}>{label ?? s("Xóa", "Delete")}</button>;
  return (
    <>
      <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={onYes}>{s("Chắc chắn", "Yes")} {(label ?? s("Xóa", "Delete")).toLowerCase()}</button>
      <button type="button" className="shop-link" onClick={() => setAsk(false)}>{s("Không", "No")}</button>
    </>
  );
}

function LeadReply({ shop, lang }: Props) {
  const s = say(lang);
  const conf = useAsync(() => api<SettingsAnswer>(`/shops/${shop.id}/care/settings`), [shop.id]);
  const { act, busy, notice } = useAct();
  return (
    <Card title={s("Khách để lại số điện thoại", "Customers who leave a phone number")}>
      {notice}
      {conf.error && <Notice kind="error">{conf.error}</Notice>}
      <p className="shop-muted">{s("Khách nhắn số điện thoại hoặc email thì NARNA lưu vào hồ sơ khách, gắn thẻ và báo qua Telegram nếu anh/chị đã bật.", "When a customer sends a phone number or email, NARNA saves it to their profile, tags them and alerts you on Telegram if you turned that on.")}</p>
      {conf.data && (
        <Check on={conf.data.settings.lead_confirm_reply} set={(on) => { if (!busy) void act(() => api(`/shops/${shop.id}/care/settings`, { method: "PUT", json: { lead_confirm_reply: on } }), s("Đã lưu.", "Saved.")).then(conf.reload); }}>
          {s("Thêm một câu vào tin trả lời: “Dạ shop đã nhận được số điện thoại của mình rồi ạ.”", "Add one line to the reply saying the shop has received the number")}
        </Check>
      )}
    </Card>
  );
}

function AgentMode({ shop, lang }: Props) {
  const s = say(lang);
  const conf = useAsync(() => api<SettingsAnswer>(`/shops/${shop.id}/care/settings`), [shop.id]);
  const { act, busy, notice } = useAct();
  const [bankId, setBankId] = useState("");
  const [accountNo, setAccountNo] = useState("");
  const [accountName, setAccountName] = useState("");
  const [shipFee, setShipFee] = useState("");
  const [freeShipOver, setFreeShipOver] = useState("");
  useEffect(() => {
    const p = conf.data?.settings.payout;
    if (!p) return;
    setBankId(p.bank_id || "");
    setAccountNo(p.account_no || "");
    setAccountName(p.account_name || "");
    setShipFee(p.shipping_fee == null ? "" : String(p.shipping_fee));
    setFreeShipOver(p.free_ship_over == null ? "" : String(p.free_ship_over));
  }, [
    conf.data?.settings.payout?.bank_id, conf.data?.settings.payout?.account_no,
    conf.data?.settings.payout?.account_name, conf.data?.settings.payout?.shipping_fee,
    conf.data?.settings.payout?.free_ship_over,
  ]);
  return (
    <Card title={s("Agent AI (gọi tool)", "AI agent (tool calling)")}>
      {notice}
      {conf.error && <Notice kind="error">{conf.error}</Notice>}
      <p className="shop-muted">{s(
        "Khi bật, NARNA dùng vòng lặp gọi tool (tra giá, lên đơn, voucher…) thay vì một lần gọi LLM. Tắt = cách cũ. Có thể ép bằng biến môi trường NANA_AGENT_MODE.",
        "When on, NARNA runs a tool-calling loop (lookup price, create order, vouchers…) instead of one LLM call. Off = legacy path. Override with NANA_AGENT_MODE.",
      )}</p>
      {conf.data && (
        <Check on={!!conf.data.settings.agent_mode} set={(on) => { if (!busy) void act(() => api(`/shops/${shop.id}/care/settings`, { method: "PUT", json: { agent_mode: on } }), s("Đã lưu.", "Saved.")).then(conf.reload); }}>
          {s("Bật agent gọi tool cho chat khách của shop này", "Enable tool-calling agent for this shop’s customer chat")}
        </Check>
      )}
      <h4 className="shop-muted" style={{ marginTop: "1rem" }}>{s("Tài khoản nhận VietQR của shop", "Shop VietQR payout account")}</h4>
      <p className="shop-muted">{s(
        "QR thanh toán đơn hàng dùng tài khoản này — không dùng tài khoản nạp tin NARNA. Chỉ chủ shop được đổi. Mã BIN và số TK chỉ gồm chữ số (không khoảng trắng). QR lấy đúng tổng đơn đã lưu; phí ship chỉ dùng số đã khai bên dưới, không đọc từ chính sách chữ.",
        "Order payment QR uses this account — never NARNA top-up. Owner-only. BIN and account must be digits only. QR amount equals the stored order total; shipping fee is the numeric field below, never parsed from free-text policy.",
      )}</p>
      {conf.data && (
        <form className="care-form" onSubmit={(e) => {
          e.preventDefault();
          const fee = shipFee.trim() === "" ? null : Number(shipFee);
          const freeOver = freeShipOver.trim() === "" ? null : Number(freeShipOver);
          void act(() => api(`/shops/${shop.id}/care/settings`, {
            method: "PUT",
            json: {
              payout: {
                bank_id: bankId, account_no: accountNo, account_name: accountName,
                shipping_fee: Number.isFinite(fee as number) ? fee : null,
                free_ship_over: Number.isFinite(freeOver as number) ? freeOver : null,
              },
            },
          }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) conf.reload(); });
        }}>
          <Field label={s("Mã ngân hàng (BIN 6–8 số)", "Bank BIN (6–8 digits)")}>
            <input value={bankId} onChange={(e) => setBankId(e.target.value)} placeholder="970422" maxLength={16} inputMode="numeric" />
          </Field>
          <Field label={s("Số tài khoản (chỉ số)", "Account number (digits only)")}>
            <input value={accountNo} onChange={(e) => setAccountNo(e.target.value)} maxLength={32} inputMode="numeric" />
          </Field>
          <Field label={s("Tên chủ tài khoản", "Account name")}>
            <input value={accountName} onChange={(e) => setAccountName(e.target.value)} maxLength={120} />
          </Field>
          <Field label={s("Phí ship (VND, để trống = chưa gồm phí ship trên QR)", "Shipping fee (VND; blank = QR states shipping excluded)")}>
            <input value={shipFee} onChange={(e) => setShipFee(e.target.value)} placeholder="30000" inputMode="numeric" />
          </Field>
          <Field label={s("Miễn ship từ (VND, tùy chọn)", "Free ship over (VND, optional)")}>
            <input value={freeShipOver} onChange={(e) => setFreeShipOver(e.target.value)} placeholder="500000" inputMode="numeric" />
          </Field>
          <button type="submit" className="btn btn-secondary" disabled={busy}>{s("Lưu tài khoản", "Save account")}</button>
        </form>
      )}
    </Card>
  );
}

// ------------------------------------------------------------------------------- saved replies
function QuickReplies({ shop, lang }: Props) {
  const s = say(lang);
  const base = `/shops/${shop.id}/care/quick-replies`;
  const list = useAsync(() => api<{ quick_replies: QuickReply[] }>(base), [shop.id]);
  const [id, setId] = useState<number | null>(null);
  const [shortcut, setShortcut] = useState("");
  const [text, setText] = useState("");
  const { act, busy, notice } = useAct();
  const reset = () => { setId(null); setShortcut(""); setText(""); };

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Câu trả lời nhanh", "Saved replies")}>
        <p className="shop-muted">{s("Trong Hộp thư, gõ / rồi chữ gọi tắt để chèn câu soạn sẵn, ví dụ /gia. Anh/chị đọc lại rồi mới bấm Gửi.", "In the inbox, type / and the shortcut to insert a saved reply, for example /price. You read it before sending.")}</p>
        <form className="care-form" onSubmit={(e) => { e.preventDefault(); void act(() => api(id ? `${base}/${id}` : base, { method: id ? "PUT" : "POST", json: { shortcut, text } }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) { reset(); list.reload(); } }); }}>
          <Field label={s("Chữ gọi tắt", "Shortcut")}><input value={shortcut} maxLength={32} onChange={(e) => setShortcut(e.target.value)} placeholder="gia" /></Field>
          <Field label={s("Nội dung", "Text")} hint={VARS_HINT(s)}><textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <div className="crm-row">
            <button type="submit" className="btn btn-primary" disabled={busy || !shortcut.trim() || !text.trim()}>{id ? s("Lưu", "Save") : s("Thêm", "Add")}</button>
            {id && <button type="button" className="btn btn-secondary" onClick={reset}>{s("Hủy", "Cancel")}</button>}
          </div>
        </form>
        {list.error && <Notice kind="error">{list.error}</Notice>}
        <ul className="crm-cards">
          {list.data?.quick_replies.map((q) => (
            <li key={q.id} className="care-item">
              <strong>/{q.shortcut}</strong>
              <p className="care-text">{q.text}</p>
              <div className="crm-row">
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => { setId(q.id); setShortcut(q.shortcut); setText(q.text); }}>{s("Sửa", "Edit")}</button>
                <Remove s={s} busy={busy} onYes={() => act(() => api(`${base}/${q.id}`, { method: "DELETE" })).then(list.reload)} />
              </div>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------- settings shared by orders and appointments
type Msg = { on: boolean; text: string };
type Settings = {
  orders: Record<"confirmed" | "shipping" | "completed" | "canceled", Msg>;
  appointments: { confirm: Msg; remind: Msg & { before_minutes: number[] } };
  lead_confirm_reply: boolean;
  agent_mode?: boolean;
  payout?: {
    bank_id: string; account_no: string; account_name: string;
    shipping_fee?: number | null; free_ship_over?: number | null;
  };
};
type SettingsAnswer = { settings: Settings; variables: Record<string, string[]> };

function MessageEditor({ title, value, onChange, vars, s, children }: { title: string; value: Msg; onChange: (m: Msg) => void; vars: string[]; s: Say; children?: ReactNode }) {
  return (
    <div className="care-item">
      <Check on={value.on} set={(on) => onChange({ ...value, on })}><strong>{title}</strong></Check>
      {children}
      <Field label={s("Nội dung", "Text")} hint={`${s("Dùng được", "You can use")}: ${vars.join(" ")}`}>
        <textarea rows={3} value={value.text} onChange={(e) => onChange({ ...value, text: e.target.value })} />
      </Field>
    </div>
  );
}

function OrderMessages({ shop, lang }: Props) {
  const s = say(lang);
  const loaded = useAsync(() => api<SettingsAnswer>(`/shops/${shop.id}/care/settings`), [shop.id]);
  const [draft, setDraft] = useState<Settings["orders"] | null>(null);
  const { act, busy, notice } = useAct();
  const orders = draft ?? loaded.data?.settings.orders;
  const titles: [keyof Settings["orders"], string][] = [
    ["confirmed", s("Khi xác nhận đơn", "When an order is confirmed")],
    ["shipping", s("Khi bắt đầu giao", "When it ships")],
    ["completed", s("Khi giao xong", "When it is delivered")],
    ["canceled", s("Khi hủy đơn", "When it is canceled")],
  ];
  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Tin báo theo đơn hàng", "Order updates")}>
        <p className="shop-muted">{s("Đơn đổi trạng thái thì một phút sau khách nhận tin. Mỗi trạng thái chỉ nhắn một lần. Nếu khách đã im quá 24 giờ, Facebook không cho gửi, NARNA sẽ báo để anh/chị gọi.", "One minute after an order changes status the customer gets this message, once per status. If the customer has been silent for more than 24 hours Facebook blocks it and NARNA asks you to call.")}</p>
        {loaded.error && <Notice kind="error">{loaded.error}</Notice>}
        {orders && loaded.data && titles.map(([key, title]) => (
          <MessageEditor key={key} title={title} value={orders[key]} vars={loaded.data!.variables.order} s={s} onChange={(m) => setDraft({ ...orders, [key]: m })} />
        ))}
        {orders && <button type="button" className="btn btn-primary" disabled={busy || !draft} onClick={() => act(() => api(`/shops/${shop.id}/care/settings`, { method: "PUT", json: { orders } }), s("Đã lưu.", "Saved."))}>{s("Lưu", "Save")}</button>}
      </Card>
      <History shop={shop} lang={lang} kinds={["order"]} />
    </div>
  );
}

// ------------------------------------------------------------------------------- appointments
type Appointment = {
  id: number; conversation_id: number | null; customer_name: string; phone: string; service: string; start_at: string; minutes: number;
  note: string; status: "booked" | "done" | "canceled" | "no_show"; reminder: { status: string; at: string; detail: string } | null;
};
const blankAppointment = { conversation_id: "", customer_name: "", phone: "", service: "", start_at: "", minutes: 60, note: "" };

function Appointments({ shop, lang }: Props) {
  const s = say(lang);
  const base = `/shops/${shop.id}/care/appointments`;
  const list = useAsync(() => api<{ appointments: Appointment[] }>(base), [shop.id]);
  const chats = useAsync(() => api<{ conversations: { id: number; customer_name: string; psid: string; platform: string }[] }>(`/shops/${shop.id}/conversations`), [shop.id]);
  const conf = useAsync(() => api<SettingsAnswer>(`/shops/${shop.id}/care/settings`), [shop.id]);
  const [form, setForm] = useState(blankAppointment);
  const [move, setMove] = useState<{ id: number; at: string } | null>(null);
  const [draft, setDraft] = useState<Settings["appointments"] | null>(null);
  const { act, busy, notice, setMsg } = useAct();
  const ap = draft ?? conf.data?.settings.appointments;
  const STATUS: Record<Appointment["status"], [string, "info" | "ok" | "muted" | "bad"]> = {
    booked: [s("Đã đặt", "Booked"), "info"], done: [s("Đã đến", "Done"), "ok"],
    canceled: [s("Đã hủy", "Canceled"), "muted"], no_show: [s("Không đến", "No-show"), "bad"],
  };
  const time = (iso: string) => new Intl.DateTimeFormat(lang === "en" ? "en-GB" : "vi-VN", { timeZone: shop.timezone || "Asia/Ho_Chi_Minh", weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));

  const add = () => act(async () => {
    const out = await api<{ overlaps: { customer_name: string; start_at: string }[] }>(base, { method: "POST", json: { ...form, conversation_id: form.conversation_id ? Number(form.conversation_id) : null } });
    setForm(blankAppointment);
    list.reload();
    const twin = out.overlaps[0];
    setTimeout(() => setMsg({ kind: "ok", text: twin ? s(`Đã đặt lịch. Lưu ý trùng giờ với ${twin.customer_name} lúc ${time(twin.start_at)}.`, `Booked. It overlaps with ${twin.customer_name} at ${time(twin.start_at)}.`) : s("Đã đặt lịch.", "Booked.") }));
  });
  const patch = (id: number, json: Record<string, unknown>) => act(() => api(`${base}/${id}`, { method: "PATCH", json })).then(() => { setMove(null); list.reload(); });
  const before = ap?.remind.before_minutes ?? [];
  const reminder = (a: Appointment) => {
    if (!a.reminder || a.status !== "booked") return null;
    if (a.reminder.status === "scheduled") return s(`Sẽ nhắn khách lúc ${time(a.reminder.at)}`, `Will message at ${time(a.reminder.at)}`);
    if (a.reminder.status === "sent") return s("Đã nhắn khách", "Customer messaged");
    return `${s("Chưa nhắn được", "Not sent")}: ${a.reminder.detail}`;
  };

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Đặt lịch hẹn", "New appointment")}>
        <form className="care-form" onSubmit={(e) => { e.preventDefault(); void add(); }}>
          <div className="shop-form-grid">
            <Field label={s("Khách đã nhắn tin", "Customer from the inbox")} hint={s("Chọn khách ở đây thì NARNA mới nhắn nhắc lịch được.", "Reminders can only go to a customer picked here.")}>
              <select value={form.conversation_id} onChange={(e) => { const c = chats.data?.conversations.find((x) => String(x.id) === e.target.value); setForm({ ...form, conversation_id: e.target.value, customer_name: c?.customer_name || form.customer_name }); }}>
                <option value="">{s("Khách gọi điện hoặc tới trực tiếp", "Phone or walk-in customer")}</option>
                {chats.data?.conversations.map((c) => <option key={c.id} value={c.id}>{c.customer_name || `…${c.psid.slice(-4)}`} ({channelLabel(c.platform, lang)})</option>)}
              </select>
            </Field>
            <Field label={s("Tên khách", "Name")}><input value={form.customer_name} onChange={(e) => setForm({ ...form, customer_name: e.target.value })} /></Field>
            <Field label={s("Số điện thoại", "Phone")}><input type="tel" value={form.phone} onChange={(e) => setForm({ ...form, phone: e.target.value })} /></Field>
            <Field label={s("Dịch vụ", "Service")}><input value={form.service} onChange={(e) => setForm({ ...form, service: e.target.value })} placeholder={s("Cắt tóc, khám răng…", "Haircut, check-up…")} /></Field>
            <Field label={s("Giờ hẹn", "Time")}><input type="datetime-local" required value={form.start_at} onChange={(e) => setForm({ ...form, start_at: e.target.value })} /></Field>
            <Field label={s("Số phút", "Minutes")}><input type="number" min={5} max={1440} value={form.minutes} onChange={(e) => setForm({ ...form, minutes: Number(e.target.value) || 60 })} /></Field>
          </div>
          <Field label={s("Ghi chú", "Note")}><input value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></Field>
          <button type="submit" className="btn btn-primary" disabled={busy || !form.start_at || !(form.customer_name.trim() || form.conversation_id)}>{s("Đặt lịch", "Book")}</button>
        </form>
      </Card>
      <Card title={s("Lịch sắp tới", "Upcoming")}>
        {list.error && <Notice kind="error">{list.error}</Notice>}
        {list.data?.appointments.length === 0 && <p className="shop-muted">{s("Chưa có lịch hẹn nào từ hôm nay.", "Nothing booked from today on.")}</p>}
        <ul className="crm-cards">
          {list.data?.appointments.map((a) => (
            <li key={a.id} className="care-item">
              <div className="crm-card-top"><strong>{time(a.start_at)} · {a.customer_name}</strong><Badge tone={STATUS[a.status][1]}>{STATUS[a.status][0]}</Badge></div>
              <p className="shop-muted">{[a.service, minutesLabel(a.minutes, lang === "en"), a.note, reminder(a)].filter(Boolean).join(" · ")}</p>
              {a.status === "booked" && (
                <div className="crm-row">
                  {a.phone && <a className="btn btn-secondary btn-sm" href={`tel:${a.phone}`}>{s("Gọi", "Call")} {a.phone}</a>}
                  <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => patch(a.id, { status: "done" })}>{s("Đã đến", "Done")}</button>
                  <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => patch(a.id, { status: "no_show" })}>{s("Không đến", "No-show")}</button>
                  {move?.id === a.id ? (
                    <>
                      <input type="datetime-local" aria-label={s("Giờ mới", "New time")} value={move.at} onChange={(e) => setMove({ id: a.id, at: e.target.value })} />
                      <button type="button" className="btn btn-primary btn-sm" disabled={busy || !move.at} onClick={() => patch(a.id, { start_at: move.at })}>{s("Lưu giờ mới", "Save time")}</button>
                    </>
                  ) : <button type="button" className="btn btn-secondary btn-sm" onClick={() => setMove({ id: a.id, at: "" })}>{s("Đổi giờ", "Move")}</button>}
                  <Remove s={s} busy={busy} label={s("Hủy lịch", "Cancel")} onYes={() => patch(a.id, { status: "canceled" })} />
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>
      {ap && conf.data && (
        <Card title={s("Tin nhắn tự động cho lịch hẹn", "Automatic appointment messages")}>
          <p className="shop-muted">{s("Facebook chỉ cho gửi trong 24 giờ từ tin cuối của khách. Quá hạn thì NARNA báo để anh/chị gọi.", "Facebook only allows messages within 24 hours of the customer's last one. After that NARNA asks you to call.")}</p>
          <MessageEditor title={s("Xác nhận ngay khi đặt hoặc đổi giờ", "Confirm when booked or moved")} value={ap.confirm} vars={conf.data.variables.appointment} s={s} onChange={(confirm) => setDraft({ ...ap, confirm })} />
          <MessageEditor title={s("Nhắc trước giờ hẹn", "Remind before the appointment")} value={ap.remind} vars={conf.data.variables.appointment} s={s} onChange={(m) => setDraft({ ...ap, remind: { ...ap.remind, ...m } })}>
            <div className="crm-row">
              {[30, 60, 120, 180, 720, 1440].map((m) => (
                <Check key={m} on={before.includes(m)} set={(on) => setDraft({ ...ap, remind: { ...ap.remind, before_minutes: on ? [...before, m] : before.filter((x) => x !== m) } })}>{minutesLabel(m, lang === "en")}</Check>
              ))}
            </div>
          </MessageEditor>
          <button type="button" className="btn btn-primary" disabled={busy || !draft || before.length === 0 || before.length > 3} onClick={() => act(() => api(`/shops/${shop.id}/care/settings`, { method: "PUT", json: { appointments: ap } }), s("Đã lưu.", "Saved.")).then(() => list.reload())}>{s("Lưu", "Save")}</button>
          {(before.length === 0 || before.length > 3) && <p className="shop-muted">{s("Chọn từ 1 đến 3 mốc nhắc.", "Pick 1 to 3 reminder times.")}</p>}
        </Card>
      )}
    </div>
  );
}

// ------------------------------------------------------------------------------- follow-up steps
type Step = { after_minutes: number; text: string };
type SequenceForm = { name: string; trigger: "quiet" | "tag"; tag: string; steps: Step[]; enabled: boolean };
type Sequence = SequenceForm & { id: number; counts: Record<string, number> };
const DELAYS = [30, 60, 120, 180, 360, 720, 1080, 1320];

function Sequences({ shop, lang }: Props) {
  const s = say(lang);
  const base = `/shops/${shop.id}/care/sequences`;
  const list = useAsync(() => api<{ sequences: Sequence[] }>(base), [shop.id]);
  const [edit, setEdit] = useState<{ id: number | null; form: SequenceForm } | null>(null);
  const { act, busy, notice } = useAct();
  const f = edit?.form;
  const set = (patch: Partial<SequenceForm>) => edit && setEdit({ ...edit, form: { ...edit.form, ...patch } });
  const setStep = (i: number, patch: Partial<Step>) => f && set({ steps: f.steps.map((x, j) => (j === i ? { ...x, ...patch } : x)) });
  const start: SequenceForm = {
    name: s("Hỏi thăm khách chưa chốt", "Check in with undecided customers"), trigger: "quiet", tag: "", enabled: true,
    steps: [{ after_minutes: 120, text: s("Dạ {ten} còn phân vân gì không ạ? {shop} tư vấn thêm cho mình nhé.", "Hi {ten}, any questions? {shop} is happy to help.") }],
  };

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Chuỗi chăm sóc", "Follow-up messages")} actions={!edit && <button type="button" className="btn btn-primary btn-sm" onClick={() => setEdit({ id: null, form: start })}>{s("Thêm chuỗi", "Add")}</button>}>
        <p className="shop-muted">{s("Khách hỏi rồi im lặng thì NARNA nhắn hỏi thăm giúp. Tự dừng khi khách nhắn lại, đã đặt đơn, đang chờ nhân viên, có thẻ “Không nhắn” hoặc bảo đừng nhắn. Chỉ dùng cho Messenger và Instagram, không gửi từ 22 giờ đến 8 giờ.", "When a customer asks and goes quiet, NARNA checks in for you. It stops when they write back, order, wait for a person, have the “Không nhắn” tag or ask you to stop. Messenger and Instagram only, never between 22:00 and 8:00.")}</p>
        {list.error && <Notice kind="error">{list.error}</Notice>}
        {f && edit && (
          <form className="care-form" onSubmit={(e) => { e.preventDefault(); void act(() => api(edit.id ? `${base}/${edit.id}` : base, { method: edit.id ? "PUT" : "POST", json: f }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) { setEdit(null); list.reload(); } }); }}>
            <Field label={s("Tên chuỗi", "Name")}><input value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
            <div className="shop-form-grid">
              <Field label={s("Bắt đầu khi", "Starts when")}>
                <select value={f.trigger} onChange={(e) => set({ trigger: e.target.value as SequenceForm["trigger"] })}>
                  <option value="quiet">{s("Khách hỏi rồi im lặng", "The customer goes quiet")}</option>
                  <option value="tag">{s("Khách được gắn thẻ", "The customer gets a tag")}</option>
                </select>
              </Field>
              {f.trigger === "tag" && <Field label={s("Thẻ", "Tag")}><input value={f.tag} maxLength={32} onChange={(e) => set({ tag: e.target.value })} /></Field>}
            </div>
            {f.steps.map((step, i) => (
              <div key={i} className="care-item">
                <div className="crm-row">
                  <strong>{s("Tin", "Message")} {i + 1}</strong> {s("sau", "after")}
                  <select aria-label={s(`Tin ${i + 1} gửi sau`, `Message ${i + 1} delay`)} value={step.after_minutes} onChange={(e) => setStep(i, { after_minutes: Number(e.target.value) })}>
                    {(DELAYS.includes(step.after_minutes) ? DELAYS : [...DELAYS, step.after_minutes]).map((m) => <option key={m} value={m}>{minutesLabel(m, lang === "en")}</option>)}
                  </select>
                  {f.steps.length > 1 && <button type="button" className="shop-link" onClick={() => set({ steps: f.steps.filter((_, j) => j !== i) })}>{s("Bỏ tin này", "Remove")}</button>}
                </div>
                <textarea rows={3} aria-label={s(`Nội dung tin ${i + 1}`, `Text of message ${i + 1}`)} value={step.text} onChange={(e) => setStep(i, { text: e.target.value })} />
              </div>
            ))}
            <p className="shop-muted">{VARS_HINT(s)}</p>
            {f.steps.length < 3 && <button type="button" className="btn btn-secondary btn-sm" onClick={() => set({ steps: [...f.steps, { after_minutes: DELAYS.find((d) => d > Math.max(...f.steps.map((x) => x.after_minutes))) ?? 1380, text: "" }] })}>{s("Thêm tin", "Add a message")}</button>}
            <Check on={f.enabled} set={(enabled) => set({ enabled })}>{s("Đang bật (chỉ áp dụng cho khách từ lúc bật)", "On (applies to customers from now on)")}</Check>
            <div className="crm-row">
              <button type="submit" className="btn btn-primary" disabled={busy || !f.name.trim() || f.steps.some((x) => !x.text.trim())}>{s("Lưu", "Save")}</button>
              <button type="button" className="btn btn-secondary" onClick={() => setEdit(null)}>{s("Hủy", "Cancel")}</button>
            </div>
          </form>
        )}
        {list.data?.sequences.length === 0 && !edit && <p className="shop-muted">{s("Chưa có chuỗi nào.", "None yet.")}</p>}
        <ul className="crm-cards">
          {list.data?.sequences.filter((q) => q.id !== edit?.id).map((q) => (
            <li key={q.id} className="care-item">
              <div className="crm-card-top"><strong>{q.name}</strong><Badge tone={q.enabled ? "ok" : "muted"}>{q.enabled ? s("Đang bật", "On") : s("Đang tắt", "Off")}</Badge></div>
              <p className="shop-muted">{q.trigger === "tag" ? `${s("Thẻ", "Tag")} ${q.tag}` : s("Khách im lặng", "Customer goes quiet")} · {q.steps.map((x) => minutesLabel(x.after_minutes, lang === "en")).join(", ")} · {s("đã gửi", "sent")} {q.counts.sent ?? 0} · {s("đang chờ", "waiting")} {q.counts.scheduled ?? 0}</p>
              <div className="crm-row">
                <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => act(() => api(`${base}/${q.id}`, { method: "PUT", json: { ...q, enabled: !q.enabled } })).then(list.reload)}>{q.enabled ? s("Tắt", "Turn off") : s("Bật", "Turn on")}</button>
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEdit({ id: q.id, form: q })}>{s("Sửa", "Edit")}</button>
                <Remove s={s} busy={busy} onYes={() => act(() => api(`${base}/${q.id}`, { method: "DELETE" })).then(list.reload)} />
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <History shop={shop} lang={lang} kinds={["sequence"]} />
    </div>
  );
}

// ------------------------------------------------------------------------------- bulk messages
type Filters = { tag: string; channel: string; bought: string };
type Campaign = { id: number; name: string; text: string; run_at: string; status: "scheduled" | "sending" | "done" | "canceled"; counts: Record<string, number> };
type Reach = { reach: number; names: string[]; left_out: { why: string; count: number }[] };

function Campaigns({ shop, lang }: Props) {
  const s = say(lang);
  const base = `/shops/${shop.id}/care/campaigns`;
  const list = useAsync(() => api<{ campaigns: Campaign[] }>(base), [shop.id]);
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [runAt, setRunAt] = useState("");
  const [filters, setFilters] = useState<Filters>({ tag: "", channel: "", bought: "" });
  const [reach, setReach] = useState<Reach | null>(null);
  const { act, busy, notice } = useAct();
  const setF = (patch: Partial<Filters>) => { setFilters({ ...filters, ...patch }); setReach(null); };
  const STATUS: Record<Campaign["status"], [string, "info" | "warn" | "ok" | "muted"]> = {
    scheduled: [s("Đã hẹn giờ", "Scheduled"), "info"], sending: [s("Đang gửi", "Sending"), "warn"], done: [s("Đã gửi xong", "Done"), "ok"], canceled: [s("Đã hủy", "Canceled"), "muted"],
  };
  const send = () => act(() => api(base, { method: "POST", json: { name, text, filters, run_at: runAt || null } }), runAt ? s("Đã hẹn giờ gửi.", "Scheduled.") : s("Đang gửi. Bấm Tải lại để xem kết quả.", "Sending. Refresh to see the result.")).then((ok) => { if (ok) { setName(""); setText(""); setRunAt(""); setReach(null); list.reload(); } });

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Gửi tin hàng loạt", "Bulk message")}>
        <p className="shop-muted">{s("Facebook và Instagram chỉ cho nhắn khách đã viết cho shop trong 24 giờ qua. NARNA chỉ gửi cho nhóm này để Page không bị khóa.", "Facebook and Instagram only allow messages to people who wrote to you in the last 24 hours. NARNA sends to that group only, so your Page stays safe.")}</p>
        <div className="care-form">
          <Field label={s("Tên đợt gửi", "Name")}><input value={name} onChange={(e) => setName(e.target.value)} placeholder={s("Hàng mới về", "New arrivals")} /></Field>
          <div className="shop-form-grid">
            <Field label={s("Thẻ khách (tùy chọn)", "Tag (optional)")}><input value={filters.tag} maxLength={32} onChange={(e) => setF({ tag: e.target.value })} /></Field>
            <Field label={s("Kênh", "Channel")}>
              <select value={filters.channel} onChange={(e) => setF({ channel: e.target.value })}><option value="">{s("Messenger và Instagram", "Messenger and Instagram")}</option><option value="messenger">Messenger</option><option value="instagram">Instagram</option></select>
            </Field>
            <Field label={s("Mua hàng", "Orders")}>
              <select value={filters.bought} onChange={(e) => setF({ bought: e.target.value })}><option value="">{s("Tất cả", "Everyone")}</option><option value="yes">{s("Đã từng mua", "Has bought")}</option><option value="no">{s("Chưa mua", "Has not bought")}</option></select>
            </Field>
            <Field label={s("Giờ gửi", "Send at")} hint={s("Để trống là gửi ngay. Từ 22 giờ đến 8 giờ sẽ chờ tới sáng.", "Empty means now. Between 22:00 and 8:00 it waits until morning.")}><input type="datetime-local" value={runAt} onChange={(e) => setRunAt(e.target.value)} /></Field>
          </div>
          <Field label={s("Nội dung", "Text")} hint={VARS_HINT(s)}><textarea rows={4} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act(async () => setReach(await api<Reach>(`${base}/preview`, { method: "POST", json: filters })))}>{s("Xem gửi được bao nhiêu khách", "See who can be reached")}</button>
          {reach && (
            <div className="care-preview">
              <p><strong>{s(`Gửi được cho ${reach.reach} khách`, `${reach.reach} customers can be reached`)}</strong>{reach.names.length > 0 && `: ${reach.names.join(", ")}${reach.reach > reach.names.length ? "…" : ""}`}</p>
              {reach.left_out.map((x) => <p key={x.why} className="shop-muted">{s("Bỏ qua", "Left out")} {x.count}: {x.why}</p>)}
              {runAt && <p className="shop-muted">{s("Danh sách sẽ được tính lại đúng giờ gửi.", "The list is worked out again at sending time.")}</p>}
              <button type="button" className="btn btn-primary" disabled={busy || !name.trim() || !text.trim() || (!runAt && reach.reach === 0)} onClick={send}>{runAt ? s("Hẹn giờ gửi", "Schedule") : s(`Gửi cho ${reach.reach} khách`, `Send to ${reach.reach} customers`)}</button>
            </div>
          )}
        </div>
      </Card>
      <Card title={s("Các đợt đã tạo", "Campaigns")} actions={<button type="button" className="btn btn-secondary btn-sm" onClick={list.reload}>{s("Tải lại", "Refresh")}</button>}>
        {list.error && <Notice kind="error">{list.error}</Notice>}
        {list.data?.campaigns.length === 0 && <p className="shop-muted">{s("Chưa có đợt gửi nào.", "None yet.")}</p>}
        <ul className="crm-cards">
          {list.data?.campaigns.map((c) => (
            <li key={c.id} className="care-item">
              <div className="crm-card-top"><strong>{c.name}</strong><Badge tone={STATUS[c.status][1]}>{STATUS[c.status][0]}</Badge></div>
              <p className="shop-muted">{fmtTime(c.run_at, lang)} · {s("đã gửi", "sent")} {c.counts.sent ?? 0} · {s("đang chờ", "waiting")} {(c.counts.scheduled ?? 0) + (c.counts.sending ?? 0)} · {s("bỏ qua", "left out")} {c.counts.skipped ?? 0} · {s("lỗi", "failed")} {c.counts.failed ?? 0}</p>
              <p className="care-text">{c.text}</p>
              {(c.status === "scheduled" || c.status === "sending") && <Remove s={s} busy={busy} label={s("Dừng gửi", "Stop")} onYes={() => act(() => api(`${base}/${c.id}/cancel`, { method: "POST" })).then(list.reload)} />}
            </li>
          ))}
        </ul>
      </Card>
      <History shop={shop} lang={lang} kinds={["campaign"]} />
    </div>
  );
}

// ------------------------------------------------------------------------------- history
type Sent = { id: number; kind: string; customer_name: string; status: string; detail: string; text: string; at: string };

function History({ shop, lang, kinds }: Props & { kinds: string[] }) {
  const s = say(lang);
  const list = useAsync(() => api<{ history: Sent[] }>(`/shops/${shop.id}/care/history`), [shop.id]);
  const rows = (list.data?.history ?? []).filter((h) => kinds.includes(h.kind)).slice(0, 30);
  if (!rows.length) return null;
  const STATUS: Record<string, [string, "ok" | "info" | "muted" | "bad"]> = {
    sent: [s("Đã gửi", "Sent"), "ok"], scheduled: [s("Đang chờ", "Waiting"), "info"], sending: [s("Đang gửi", "Sending"), "info"],
    skipped: [s("Không gửi", "Not sent"), "muted"], failed: [s("Lỗi", "Failed"), "bad"],
  };
  return (
    <Card title={s("Tin gần đây", "Recent messages")} actions={<button type="button" className="btn btn-secondary btn-sm" onClick={list.reload}>{s("Tải lại", "Refresh")}</button>}>
      <ul className="crm-cards">
        {rows.map((h) => (
          <li key={h.id} className="care-item">
            <div className="crm-card-top"><strong>{h.customer_name || s("Khách", "Customer")}</strong><Badge tone={STATUS[h.status]?.[1] ?? "muted"}>{STATUS[h.status]?.[0] ?? h.status}</Badge></div>
            <p className="shop-muted">{fmtTime(h.at, lang)}{h.detail ? ` · ${h.detail}` : ""}</p>
            {h.status === "sent" && <p className="care-text">{h.text}</p>}
          </li>
        ))}
      </ul>
    </Card>
  );
}

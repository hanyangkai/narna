import { FormEvent, useCallback, useEffect, useState } from "react";
import { useLang } from "../../i18n";
import { API_BASE } from "../shop/shopApi";
import "./money.css";

type Item = { name: string; unit: string; quantity: number | string; unitPrice: number | string | null };
type Quote = {
  id: string; code: string; title: string; customer: string; phone: string; email: string; items: Item[]; discount: number; vatPercent: number | null;
  total: number; paid: number; owed: number; note: string; dueOn: string; status: "draft" | "approved" | "sent" | "paid" | "cancelled";
  url: string; overdueDays: number; missingPrice: boolean; message: string;
};
type Reminder = { id: number; code: string; customer: string; phone: string; email: string; owed: number; days: number; text: string; status: "draft" | "approved" };
type Account = { seller: string; phone: string; address: string; taxCode: string; bank: string; accountNo: string; accountName: string };
type Data = { quotes: Quote[]; reminders: Reminder[]; owed: number; overdue: number; account: Account; banks: { id: string; name: string }[]; canApprove: boolean; canEmail: boolean };
type Draft = { id?: string; customer: string; phone: string; email: string; title: string; items: Item[]; discount: string; vatPercent: string; dueOn: string; note: string };

const EMPTY: Item = { name: "", unit: "", quantity: 1, unitPrice: "" };
const BLANK: Draft = { customer: "", phone: "", email: "", title: "", items: [EMPTY], discount: "", vatPercent: "", dueOn: "", note: "" };
export const vnd = (value: number) => `${Math.round(value).toLocaleString("vi-VN")}đ`;
const day = (iso: string) => iso.split("-").reverse().join("/");
/** Zalo opens a chat by phone number. It cannot take the text, so the text is copied first. */
const zalo = (phone: string) => `https://zalo.me/${phone.replace(/\D/g, "").replace(/^84/, "0")}`;

export function MoneyPane({ apiKey }: { apiKey: string }) {
  const { lang } = useLang();
  const L = (vi: string, en: string) => (lang === "vi" ? vi : en);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [copied, setCopied] = useState("");
  const [words, setWords] = useState<Record<number, string>>({});
  const [filter, setFilter] = useState("all");
  const [part, setPart] = useState<{ id: string; amount: string } | null>(null);

  const call = useCallback(async (path: string, method = "GET", body?: unknown) => {
    const res = await fetch(`${API_BASE}${path}`, {
      method,
      headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const out = await res.json().catch(() => ({}));
    if (!res.ok) {
      const reason = typeof out.detail === "string" ? out.detail : "";
      throw new Error(res.status === 403 ? L("Bạn chưa có quyền làm việc này. Hãy nhờ chủ tài khoản.", "You do not have permission for this. Ask the account owner.") : reason || L("Chưa làm được, bạn thử lại nhé.", "That did not work. Please try again."));
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiKey, lang]);

  const load = useCallback(() => call("/v1/receivables").then(setData).catch((err: Error) => setError(err.message)), [call]);
  useEffect(() => { void load(); }, [load]);

  const act = async (path: string, method = "POST", body?: unknown, after?: () => void) => {
    setBusy(true);
    setError("");
    try {
      await call(path, method, body);
      after?.();
      await load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const copy = (key: string, text: string) => navigator.clipboard?.writeText(text).then(() => setCopied(key), () => setError(L("Chưa chép được.", "Could not copy.")));

  if (!data) return <section className="app-panel">{error ? <p className="app-error-inline" role="alert">{error}</p> : <p className="app-muted">{L("Đang tải…", "Loading…")}</p>}</section>;

  const status = (quote: Quote) => {
    if (quote.overdueDays) return L(`Quá hạn ${quote.overdueDays} ngày`, `${quote.overdueDays} days overdue`);
    return { draft: L("Nháp", "Draft"), approved: L("Đã duyệt, chưa gửi", "Approved, not sent"), sent: quote.paid ? L("Đã trả một phần", "Partly paid") : L("Chờ khách trả", "Waiting for payment"), paid: L("Đã thu đủ", "Paid"), cancelled: L("Đã hủy", "Cancelled") }[quote.status];
  };
  const shown = data.quotes.filter((quote) => filter === "all" || (filter === "owed" ? quote.status === "sent" : quote.overdueDays > 0));
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!draft) return;
    const { id, ...body } = draft;
    void act(id ? `/v1/customer-quotes/${id}` : "/v1/customer-quotes", id ? "PATCH" : "POST", { ...body, items: body.items.filter((item) => item.name.trim()) }, () => setDraft(null));
  };
  const item = (index: number, patch: Partial<Item>) => setDraft((now) => now && { ...now, items: now.items.map((row, i) => (i === index ? { ...row, ...patch } : row)) });
  /** Ways to send one approved text: the business's own Gmail, Zalo by phone number, or a copy. */
  const send = (key: string, text: string, phone: string, email: string, base: string) => (
    <>
      <button type="button" onClick={() => void copy(key, text)}>{copied === key ? L("Đã chép", "Copied") : L("Chép lời nhắn", "Copy message")}</button>
      {phone ? <a href={zalo(phone)} target="_blank" rel="noreferrer" onClick={() => void copy(key, text)}>{L("Chép và mở Zalo", "Copy and open Zalo")}</a> : null}
      {email && data.canEmail ? <button type="button" disabled={busy} onClick={() => void act(`${base}/email`)}>{L("Gửi bằng Gmail", "Send with Gmail")}</button> : null}
      <button type="button" disabled={busy} onClick={() => void act(`${base}/sent`)}>{L("Đánh dấu đã gửi", "Mark as sent")}</button>
    </>
  );

  return (
    <section className="app-panel money">
      {error ? <p className="app-error-inline" role="alert">{error}</p> : null}
      <div className="money-sums">
        <div><span>{L("Khách còn nợ", "Customers owe")}</span><strong>{vnd(data.owed)}</strong></div>
        <div className={data.overdue ? "is-late" : ""}><span>{L("Trong đó quá hạn", "Overdue")}</span><strong>{vnd(data.overdue)}</strong></div>
        <div className="money-actions">
          <button type="button" className="is-main" onClick={() => setDraft({ ...BLANK, items: [{ ...EMPTY }] })}>{L("Lập báo giá", "New quote")}</button>
          <button type="button" disabled={busy || !data.overdue} onClick={() => void act("/v1/debt-reminders")}>{L("Soạn lời nhắc nợ", "Draft reminders")}</button>
          {data.canApprove ? <button type="button" onClick={() => setAccount({ ...data.account })}>{L("Tài khoản nhận tiền", "Bank account")}</button> : null}
        </div>
      </div>
      {!data.account.accountNo ? <p className="app-muted">{L("Chưa có tài khoản nhận tiền nên báo giá chưa có mã VietQR.", "Add a bank account so that quotes carry a VietQR code.")}</p> : null}

      {account ? (
        <form className="money-form" onSubmit={(event) => { event.preventDefault(); void act("/v1/receivables/account", "PUT", account, () => setAccount(null)); }}>
          <h2>{L("Tài khoản nhận tiền", "Bank account")}</h2>
          <div className="money-grid">
            {([["seller", L("Tên cửa hàng hoặc công ty", "Business name")], ["phone", L("Điện thoại", "Phone")], ["address", L("Địa chỉ", "Address")], ["taxCode", L("Mã số thuế", "Tax code")]] as const).map(([key, label]) => (
              <label key={key}>{label}<input value={account[key]} onChange={(e) => setAccount({ ...account, [key]: e.target.value })} /></label>
            ))}
            <label>{L("Ngân hàng", "Bank")}<select value={account.bank} onChange={(e) => setAccount({ ...account, bank: e.target.value })}><option value="" />{data.banks.map((bank) => <option key={bank.id} value={bank.id}>{bank.name}</option>)}</select></label>
            <label>{L("Số tài khoản", "Account number")}<input value={account.accountNo} onChange={(e) => setAccount({ ...account, accountNo: e.target.value })} /></label>
            <label>{L("Tên chủ tài khoản", "Account holder")}<input value={account.accountName} onChange={(e) => setAccount({ ...account, accountName: e.target.value })} /></label>
          </div>
          <p className="app-muted">{L("Khách chuyển thẳng vào tài khoản này. NARNA không giữ tiền.", "Customers pay straight into this account. NARNA never holds the money.")}</p>
          <div className="money-actions"><button type="submit" className="is-main" disabled={busy}>{L("Lưu", "Save")}</button><button type="button" onClick={() => setAccount(null)}>{L("Đóng", "Close")}</button></div>
        </form>
      ) : null}

      {draft ? (
        <form className="money-form" onSubmit={save}>
          <h2>{draft.id ? L("Sửa báo giá", "Edit quote") : L("Báo giá mới", "New quote")}</h2>
          <div className="money-grid">
            <label>{L("Tên khách", "Customer")}<input required value={draft.customer} onChange={(e) => setDraft({ ...draft, customer: e.target.value })} /></label>
            <label>{L("Điện thoại", "Phone")}<input inputMode="tel" value={draft.phone} onChange={(e) => setDraft({ ...draft, phone: e.target.value })} /></label>
            <label>Email<input type="email" value={draft.email} onChange={(e) => setDraft({ ...draft, email: e.target.value })} /></label>
            <label>{L("Hạn thanh toán", "Due date")}<input type="date" value={draft.dueOn} onChange={(e) => setDraft({ ...draft, dueOn: e.target.value })} /></label>
          </div>
          {draft.items.map((row, index) => (
            <div className="money-item" key={index}>
              <input aria-label={L("Tên hàng", "Item")} placeholder={L("Tên hàng", "Item")} value={row.name} onChange={(e) => item(index, { name: e.target.value })} />
              <input aria-label={L("Đơn vị", "Unit")} placeholder={L("Đơn vị", "Unit")} value={row.unit} onChange={(e) => item(index, { unit: e.target.value })} />
              <input aria-label={L("Số lượng", "Quantity")} inputMode="decimal" value={row.quantity} onChange={(e) => item(index, { quantity: e.target.value })} />
              <input aria-label={L("Đơn giá", "Unit price")} placeholder={L("Đơn giá", "Unit price")} inputMode="numeric" value={row.unitPrice ?? ""} onChange={(e) => item(index, { unitPrice: e.target.value })} />
              <button type="button" aria-label={L("Bỏ dòng này", "Remove line")} disabled={draft.items.length < 2} onClick={() => setDraft({ ...draft, items: draft.items.filter((_, i) => i !== index) })}>×</button>
            </div>
          ))}
          <button type="button" onClick={() => setDraft({ ...draft, items: [...draft.items, { ...EMPTY }] })}>{L("Thêm dòng", "Add line")}</button>
          <div className="money-grid">
            <label>{L("Giảm giá (đ)", "Discount (đ)")}<input inputMode="numeric" value={draft.discount} onChange={(e) => setDraft({ ...draft, discount: e.target.value })} /></label>
            <label>{L("Thuế VAT (%), để trống nếu không ghi", "VAT (%), empty if none")}<input inputMode="decimal" value={draft.vatPercent} onChange={(e) => setDraft({ ...draft, vatPercent: e.target.value })} /></label>
          </div>
          <label>{L("Ghi chú, điều khoản", "Notes and terms")}<textarea rows={3} value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} /></label>
          <div className="money-actions"><button type="submit" className="is-main" disabled={busy}>{L("Lưu nháp", "Save draft")}</button><button type="button" onClick={() => setDraft(null)}>{L("Đóng", "Close")}</button></div>
        </form>
      ) : null}

      {data.reminders.length ? (
        <>
          <h2>{L("Lời nhắc nợ chờ xử lý", "Reminders to handle")}</h2>
          {data.reminders.map((row) => (
            <article className="money-row" key={row.id}>
              <header><strong>{row.customer}</strong><span className="is-late">{L(`${row.code}, quá hạn ${row.days} ngày`, `${row.code}, ${row.days} days overdue`)}</span><b>{vnd(row.owed)}</b></header>
              {row.status === "draft" ? <textarea aria-label={L("Lời nhắc", "Reminder")} rows={4} disabled={!data.canApprove} value={words[row.id] ?? row.text} onChange={(e) => setWords({ ...words, [row.id]: e.target.value })} /> : <p>{row.text}</p>}
              <div className="money-actions">
                {row.status === "approved" ? send(`r${row.id}`, row.text, row.phone, row.email, `/v1/debt-reminders/${row.id}`)
                  : data.canApprove ? <button type="button" className="is-main" disabled={busy} onClick={() => void act(`/v1/debt-reminders/${row.id}/approve`, "POST", { text: words[row.id] ?? row.text })}>{L("Duyệt", "Approve")}</button>
                  : <span className="app-muted">{L("Chờ chủ duyệt", "Waiting for the owner")}</span>}
                {data.canApprove ? <button type="button" disabled={busy} onClick={() => void act(`/v1/debt-reminders/${row.id}/dismiss`)}>{L("Bỏ qua", "Dismiss")}</button> : null}
              </div>
            </article>
          ))}
        </>
      ) : null}

      <div className="money-actions" role="group" aria-label={L("Lọc", "Filter")}>
        {([["all", L("Tất cả", "All")], ["owed", L("Chưa trả đủ", "Unpaid")], ["late", L("Quá hạn", "Overdue")]] as const).map(([key, label]) => <button key={key} type="button" aria-pressed={filter === key} onClick={() => setFilter(key)}>{label}</button>)}
      </div>
      {shown.length === 0 ? <p className="app-muted">{data.quotes.length ? L("Không có báo giá nào ở mục này.", "Nothing here.") : L("Chưa có báo giá. Bấm Lập báo giá, hoặc nhắn trong chat, ví dụ: báo giá cho chị Lan 2 bánh kem 350.000.", "No quotes yet. Press New quote, or ask in the chat.")}</p> : null}
      {shown.map((quote) => (
        <article className="money-row" key={quote.id}>
          <header><strong>{quote.customer}</strong><span className={quote.overdueDays ? "is-late" : ""}>{quote.code}, {status(quote)}{quote.dueOn && !quote.overdueDays ? L(`, hạn ${day(quote.dueOn)}`, `, due ${quote.dueOn}`) : ""}</span><b>{vnd(quote.total)}</b></header>
          <p className="app-muted">{quote.items.map((row) => `${String(row.quantity).replace(".", ",")} × ${row.name}`).join(", ").slice(0, 220)}{quote.paid && quote.owed ? L(`. Đã trả ${vnd(quote.paid)}, còn ${vnd(quote.owed)}`, `. Paid ${vnd(quote.paid)}, left ${vnd(quote.owed)}`) : ""}</p>
          {quote.missingPrice ? <p className="is-late">{L("Còn dòng chưa có đơn giá. Bấm Sửa để điền.", "A line has no price yet. Press Edit.")}</p> : null}
          <div className="money-actions">
            {quote.status === "draft" && data.canApprove ? <button type="button" className="is-main" disabled={busy || quote.missingPrice} onClick={() => void act(`/v1/customer-quotes/${quote.id}/approve`)}>{L("Duyệt", "Approve")}</button> : null}
            {quote.status === "draft" && !data.canApprove ? <span className="app-muted">{L("Chờ chủ duyệt", "Waiting for the owner")}</span> : null}
            {quote.status === "approved" ? send(quote.id, quote.message, quote.phone, quote.email, `/v1/customer-quotes/${quote.id}`) : null}
            {quote.status === "draft" || quote.status === "approved" ? <button type="button" onClick={() => setDraft({ id: quote.id, customer: quote.customer, phone: quote.phone, email: quote.email, title: quote.title, items: quote.items, discount: quote.discount ? String(quote.discount) : "", vatPercent: quote.vatPercent === null ? "" : String(quote.vatPercent), dueOn: quote.dueOn, note: quote.note })}>{L("Sửa", "Edit")}</button> : null}
            {quote.status !== "draft" && quote.status !== "cancelled" ? <a href={`/bao-gia/${quote.id}`} target="_blank" rel="noreferrer">{L("Xem như khách", "View as customer")}</a> : null}
            {quote.status === "sent" ? (part?.id === quote.id ? (
              <form className="money-paid" onSubmit={(event) => { event.preventDefault(); void act(`/v1/customer-quotes/${quote.id}/paid`, "POST", { amount: part.amount }, () => setPart(null)); }}>
                <input aria-label={L("Số tiền đã nhận", "Amount received")} inputMode="numeric" value={part.amount} onChange={(e) => setPart({ id: quote.id, amount: e.target.value })} />
                <button type="submit" className="is-main" disabled={busy}>{L("Ghi nhận", "Record")}</button>
              </form>
            ) : <button type="button" onClick={() => setPart({ id: quote.id, amount: quote.owed.toLocaleString("vi-VN") })}>{L("Đã nhận tiền", "Payment received")}</button>) : null}
            {quote.paid && data.canApprove ? <button type="button" disabled={busy} onClick={() => void act(`/v1/customer-quotes/${quote.id}/unpaid`)}>{L("Xóa ghi nhận tiền", "Undo payment")}</button> : null}
            {!quote.paid && quote.status !== "cancelled" && data.canApprove ? <button type="button" disabled={busy} onClick={() => { if (quote.status === "draft" || window.confirm(L("Hủy báo giá này? Link khách đang giữ sẽ không mở được nữa.", "Cancel this quote? The customer's link will stop working."))) void act(`/v1/customer-quotes/${quote.id}/cancel`); }}>{L("Hủy", "Cancel")}</button> : null}
          </div>
        </article>
      ))}
    </section>
  );
}

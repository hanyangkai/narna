import { FormEvent, ReactNode, useCallback, useEffect, useState } from "react";
import { useLang } from "../../i18n";
import { API_BASE } from "../shop/shopApi";
import { useMoneyApi, vnd } from "./moneyApi";

type Kind = "in" | "out";
type Entry = { id: number; kind: Kind; amount: number; category: string; note: string; method: "" | "cash" | "bank"; date: string; source: "person" | "chat" | "quote" };
type Summary = { month: string; in: number; out: number; left: number; businessIn: number; businessOut: number; groups: { kind: Kind; category: string; amount: number; count: number }[]; count: number };
type Data = { month: string; canSeeAll: boolean; total: number; entries: Entry[]; summary: Summary | null; before: Summary | null };
type Draft = { kind: Kind; amount: string; category: string; note: string; date: string; method: string; requestId: string };

const NAMES: Record<Kind, [string, string, string][]> = {
  in: [["sales", "Bán hàng", "Sales"], ["other_in", "Thu khác", "Other income"], ["owner_in", "Chủ bỏ thêm vốn", "Capital from the owner"], ["loan_in", "Tiền vay", "Loan received"]],
  out: [
    ["goods", "Nhập hàng", "Goods bought"], ["payroll", "Lương", "Payroll"], ["rent", "Mặt bằng", "Rent"], ["utilities", "Điện, nước, internet", "Power, water, internet"],
    ["ads", "Quảng cáo", "Advertising"], ["shipping", "Vận chuyển", "Shipping"], ["fees", "Phí sàn, phí ngân hàng", "Marketplace and bank fees"], ["tax", "Thuế", "Tax"],
    ["equipment", "Máy móc, dụng cụ", "Equipment"], ["other_out", "Chi khác", "Other expense"], ["owner_out", "Chủ rút dùng riêng", "Taken by the owner"], ["loan_out", "Trả nợ vay", "Loan repaid"],
  ],
};
/** Today and this month in Vietnam, where the book is kept. */
const today = () => new Date(Date.now() + 7 * 3600_000).toISOString().slice(0, 10);
const blank = (kind: Kind): Draft => ({ kind, amount: "", category: NAMES[kind][0][0], note: "", date: today(), method: "", requestId: crypto.randomUUID() });

export function CashBook({ apiKey, tabs }: { apiKey: string; tabs: ReactNode }) {
  const { lang } = useLang();
  const L = (vi: string, en: string) => (lang === "vi" ? vi : en);
  const call = useMoneyApi(apiKey);
  const [month, setMonth] = useState(() => today().slice(0, 7));
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);

  const load = useCallback(() => call(`/v1/cash-book?month=${month}`) as Promise<Data>, [call, month]);
  useEffect(() => {
    let stale = false;
    load().then((next) => { if (!stale) { setData(next); setError(""); } }, (err: Error) => { if (!stale) setError(err.message); });
    return () => { stale = true; };
  }, [load]);

  const act = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await work();
      setData(await load());
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const save = (event: FormEvent) => {
    event.preventDefault();
    if (!draft || busy) return;
    void act(async () => {
      await call("/v1/cash-book", "POST", draft);
      setDraft(null);
      if (draft.date.slice(0, 7) !== month) setMonth(draft.date.slice(0, 7));
    });
  };
  const download = () => act(async () => {
    const res = await fetch(`${API_BASE}/v1/cash-book/export?month=${month}`, { headers: { Authorization: `Bearer ${apiKey}` } });
    if (!res.ok) throw new Error(L("Chưa tải được, bạn thử lại nhé.", "Could not download. Please try again."));
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await res.blob());
    link.download = `thu-chi-${month}.xlsx`;
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 10_000);
  });
  const name = (kind: Kind, id: string) => { const row = NAMES[kind].find((item) => item[0] === id); return row ? L(row[1], row[2]) : id; };
  const against = (now: number, past: number) => (past ? L(`Tháng trước ${vnd(past)}`, `Month before ${vnd(past)}`) : now ? L("Tháng trước chưa ghi", "Nothing the month before") : "");
  const sum = data?.month === month ? data.summary : null;
  const past = data?.month === month ? data.before : null;
  const top = Math.max(1, ...(sum?.groups ?? []).map((group) => group.amount));
  const shown = data?.month === month ? data.entries : null;

  return (
    <section className="app-panel money">
      {tabs}
      {error ? <p className="app-error-inline" role="alert">{error}</p> : null}
      <div className="money-actions">
        <label className="money-month">{L("Tháng", "Month")}<input type="month" value={month} max={today().slice(0, 7)} onChange={(e) => e.target.value && setMonth(e.target.value)} /></label>
        <button type="button" className="is-main" onClick={() => setDraft(blank("out"))}>{L("Ghi khoản chi", "Add expense")}</button>
        <button type="button" onClick={() => setDraft(blank("in"))}>{L("Ghi khoản thu", "Add income")}</button>
        {sum?.count ? <button type="button" disabled={busy} onClick={() => void download()}>{L("Tải Excel", "Download Excel")}</button> : null}
      </div>

      {draft ? (
        <form className="money-form" onSubmit={save}>
          <h2>{draft.kind === "in" ? L("Khoản thu mới", "New income") : L("Khoản chi mới", "New expense")}</h2>
          <div className="money-grid">
            <label>{L("Số tiền (đ)", "Amount (đ)")}<input required autoFocus inputMode="numeric" placeholder="500.000" value={draft.amount} onChange={(e) => setDraft({ ...draft, amount: e.target.value })} /></label>
            <label>{L("Nhóm", "Group")}<select value={draft.category} onChange={(e) => setDraft({ ...draft, category: e.target.value })}>{NAMES[draft.kind].map(([id, vi, en]) => <option key={id} value={id}>{L(vi, en)}</option>)}</select></label>
            <label>{L("Ngày", "Date")}<input type="date" required max={today()} value={draft.date} onChange={(e) => setDraft({ ...draft, date: e.target.value })} /></label>
            <label>{L("Hình thức", "Paid by")}<select value={draft.method} onChange={(e) => setDraft({ ...draft, method: e.target.value })}><option value="">{L("Không ghi", "Not set")}</option><option value="cash">{L("Tiền mặt", "Cash")}</option><option value="bank">{L("Chuyển khoản", "Bank transfer")}</option></select></label>
          </div>
          <label>{L("Nội dung", "Details")}<input maxLength={300} value={draft.note} onChange={(e) => setDraft({ ...draft, note: e.target.value })} /></label>
          <div className="money-actions"><button type="submit" className="is-main" disabled={busy}>{L("Ghi vào sổ", "Save")}</button><button type="button" onClick={() => setDraft(null)}>{L("Đóng", "Close")}</button></div>
        </form>
      ) : null}

      {sum ? (
        <>
          <div className="money-sums">
            <div><span>{L("Đã thu", "Money in")}</span><strong>{vnd(sum.in)}</strong><small>{against(sum.in, past?.in ?? 0)}</small></div>
            <div><span>{L("Đã chi", "Money out")}</span><strong>{vnd(sum.out)}</strong><small>{against(sum.out, past?.out ?? 0)}</small></div>
            <div className={sum.left < 0 ? "is-late" : ""}><span>{L("Thu trừ chi", "Left")}</span><strong>{vnd(sum.left)}</strong></div>
          </div>
          {sum.groups.length ? (
            <ul className="money-groups">
              {sum.groups.map((group) => (
                <li key={group.category}><span>{name(group.kind, group.category)}</span><i className={`is-${group.kind}`} style={{ width: `${(group.amount / top) * 100}%` }} /><b>{group.kind === "in" ? "+" : "−"}{vnd(group.amount)}</b></li>
              ))}
            </ul>
          ) : null}
          <p className="app-muted">{L("Đây là tiền ra vào, chưa phải lãi: hàng còn trong kho và khoản chưa trả không nằm trong sổ. Tiền thu từ báo giá tự vào sổ. Đơn trong Bán hàng thì chưa.", "This is cash, not profit: unsold stock and unpaid bills are not in it. Payments on quotes are added by themselves. Orders in Sales are not.")}</p>
        </>
      ) : null}
      {data && !data.canSeeAll ? <p className="app-muted">{L("Bạn thấy các khoản mình đã ghi. Tổng của cửa hàng chỉ chủ và quản trị viên xem được.", "You see what you wrote. Only the owner and admins see the totals.")}</p> : null}

      {!shown ? (error ? null : <p className="app-muted">{L("Đang tải…", "Loading…")}</p>) : shown.length === 0 ? (
        <p className="app-muted">{L("Tháng này chưa có khoản nào. Bấm Ghi khoản chi, hoặc nhắn trong chat, ví dụ: hôm nay chi 500k tiền điện.", "Nothing this month. Press Add expense, or tell the chat what you spent.")}</p>
      ) : (
        <ul className="money-entries">
          {shown.map((entry) => (
            <li key={entry.id}>
              <time dateTime={entry.date}>{entry.date.slice(8)}/{entry.date.slice(5, 7)}</time>
              <div><strong>{name(entry.kind, entry.category)}</strong><span>{[entry.note, entry.method === "cash" ? L("tiền mặt", "cash") : entry.method === "bank" ? L("chuyển khoản", "bank transfer") : "", entry.source === "chat" ? L("ghi từ chat", "from chat") : entry.source === "quote" ? L("từ báo giá", "from a quote") : ""].filter(Boolean).join(", ")}</span></div>
              <b className={`is-${entry.kind}`}>{entry.kind === "in" ? "+" : "−"}{vnd(entry.amount)}</b>
              {entry.source === "quote" ? <span /> : <button type="button" disabled={busy} aria-label={L(`Xóa khoản ${vnd(entry.amount)}`, `Remove ${vnd(entry.amount)}`)} onClick={() => { if (window.confirm(L(`Xóa khoản ${vnd(entry.amount)} khỏi sổ?`, `Remove ${vnd(entry.amount)} from the book?`))) void act(() => call(`/v1/cash-book/${entry.id}`, "DELETE")); }}>×</button>}
            </li>
          ))}
        </ul>
      )}
      {shown && data && data.total > shown.length ? <p className="app-muted">{L(`Đang hiện ${shown.length} trên ${data.total} khoản. Tải Excel để xem đủ.`, `Showing ${shown.length} of ${data.total}. Download Excel for all.`)}</p> : null}
    </section>
  );
}

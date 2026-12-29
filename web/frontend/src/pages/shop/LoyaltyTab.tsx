import { useState } from "react";
import AssistantTab from "./AssistantTab";
import { Check, Remove, useAct, type Props } from "./CareTab";
import { api, fmtTime, formatMoney } from "./shopApi";
import { Badge, Card, Field, Notice, useAsync } from "./ui";
import "./care.css";
import "./crm.css";

export default function LoyaltyTab({ tab, ...props }: Props & { tab: string }) {
  return tab === "care-points" ? <Points {...props} /> : <Vouchers {...props} />;
}

const EXAMPLES_VI = ["Tạo voucher giảm 10% tối đa 50k cho đơn từ 300k, 100 mã, hết hạn cuối tháng", "Tặng voucher 50k cho khách cũ 60 ngày chưa mua", "Xem voucher"];

// ------------------------------------------------------------------------------- vouchers
type Voucher = {
  id: number; code: string; offer: string; terms: string; link: string; max_uses: number; listed: boolean; status: "active" | "off";
  problem: string | null; uses: number; discount: number; revenue: number; pending: number;
};
const blank = { kind: "percent", value: 10, gift: "", code: "", max_discount: 0, min_order: 0, max_uses: 0, per_customer: 1, last_day: "", listed: true, confirmed: false };

function Vouchers({ shop, lang }: Props) {
  const s = (vi: string, en: string) => (lang === "en" ? en : vi);
  const base = `/shops/${shop.id}/loyalty`;
  const list = useAsync(() => api<{ vouchers: Voucher[] }>(`${base}/vouchers`), [shop.id]);
  const [tick, setTick] = useState(0);
  const [form, setForm] = useState<typeof blank | null>(null);
  const [order, setOrder] = useState({ id: "", code: "" });
  const [copied, setCopied] = useState(0);
  const { act, busy, notice, setMsg } = useAct();
  const money = (n: number) => formatMoney(n, shop.currency || "VND", lang);
  const refresh = () => { list.reload(); setTick((t) => t + 1); };
  const set = (patch: Partial<typeof blank>) => form && setForm({ ...form, confirmed: false, ...patch });
  const risky = !!form && ((form.kind === "percent" && form.value > 50) || (form.kind === "amount" && !form.min_order));
  const num = (key: "value" | "max_discount" | "min_order" | "max_uses" | "per_customer", label: string, hint?: string) => form && (
    <Field label={label} hint={hint}><input type="number" min={0} value={form[key]} onChange={(e) => set({ [key]: Number(e.target.value) })} /></Field>
  );

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Ra lệnh cho Nana", "Tell Nana what to do")}>
        <p className="shop-muted">{s("Gõ một câu, Nana tạo voucher, tắt mã, báo cáo hoặc mời khách cũ quay lại. Nana luôn hỏi lại trước khi tạo mã hoặc nhắn khách.", "Type one sentence in Vietnamese. Nana creates vouchers, switches codes off, reports, or invites old customers back. Nana asks before creating a code or messaging anyone.")}</p>
        <div className="care-chat">
          <AssistantTab shop={shop} lang={lang} examples={EXAMPLES_VI} intro={s("Anh/chị muốn tạo voucher gì?", "What voucher would you like?")} onDone={refresh} />
        </div>
      </Card>
      <OldCustomers key={tick} shop={shop} lang={lang} />
      <Card
        title={s("Voucher của shop", "Vouchers")}
        actions={!form && <button type="button" className="btn btn-secondary btn-sm" onClick={() => setForm(blank)}>{s("Tạo bằng tay", "Create by hand")}</button>}
      >
        {form && (
          <form className="care-form" onSubmit={(e) => { e.preventDefault(); void act(() => api(`${base}/vouchers`, { method: "POST", json: { ...form, last_day: form.last_day || null } }), s("Đã tạo voucher.", "Voucher created.")).then((ok) => { if (ok) { setForm(null); list.reload(); } }); }}>
            <div className="shop-form-grid">
              <Field label={s("Ưu đãi", "Offer")}>
                <select value={form.kind} onChange={(e) => set({ kind: e.target.value })}>
                  <option value="percent">{s("Giảm phần trăm", "Percent off")}</option>
                  <option value="amount">{s("Giảm số tiền", "Amount off")}</option>
                  <option value="freeship">{s("Miễn phí ship", "Free shipping")}</option>
                  <option value="gift">{s("Tặng quà", "Gift")}</option>
                </select>
              </Field>
              {form.kind === "percent" && num("value", s("Giảm (%)", "Percent"))}
              {form.kind === "amount" && num("value", s("Giảm (đ)", "Amount"))}
              {form.kind === "gift" && <Field label={s("Món quà", "Gift")}><input value={form.gift} maxLength={120} onChange={(e) => set({ gift: e.target.value })} /></Field>}
              {form.kind === "percent" && num("max_discount", s("Giảm tối đa (đ)", "Maximum discount"), s("0 là không giới hạn", "0 means no limit"))}
              {num("min_order", s("Đơn tối thiểu (đ)", "Minimum order"))}
              {num("max_uses", s("Số lượt dùng", "Total uses"), s("0 là không giới hạn", "0 means no limit"))}
              {num("per_customer", s("Mỗi khách dùng mấy lần", "Uses per customer"), s("0 là không giới hạn", "0 means no limit"))}
              <Field label={s("Mã (tùy chọn)", "Code (optional)")} hint={s("Để trống thì NARNA tự đặt", "Leave empty for a random code")}><input value={form.code} maxLength={20} onChange={(e) => set({ code: e.target.value.toUpperCase() })} /></Field>
              <Field label={s("Ngày cuối dùng được", "Last day")} hint={s("Để trống là không hết hạn", "Empty means it never ends")}><input type="date" value={form.last_day} onChange={(e) => set({ last_day: e.target.value })} /></Field>
            </div>
            <Check on={form.listed} set={(listed) => set({ listed })}>{s("Nana giới thiệu mã này khi khách hỏi", "Nana may offer this code when customers ask")}</Check>
            {risky && (
              <Check on={form.confirmed} set={(confirmed) => set({ confirmed })}>
                <strong>{form.kind === "percent" ? s(`Tôi xác nhận giảm ${form.value}%`, `I confirm ${form.value}% off`) : s("Tôi xác nhận mã này không cần đơn tối thiểu", "I confirm there is no minimum order")}</strong>
              </Check>
            )}
            <div className="crm-row">
              <button type="submit" className="btn btn-primary" disabled={busy || (risky && !form.confirmed)}>{s("Tạo voucher", "Create")}</button>
              <button type="button" className="btn btn-secondary" onClick={() => setForm(null)}>{s("Hủy", "Cancel")}</button>
            </div>
          </form>
        )}
        {list.error && <Notice kind="error">{list.error}</Notice>}
        {list.data?.vouchers.length === 0 && <p className="shop-muted">{s("Chưa có voucher nào.", "None yet.")}</p>}
        <ul className="crm-cards">
          {list.data?.vouchers.map((v) => (
            <li key={v.id} className="care-item">
              <div className="crm-card-top">
                <strong>{v.code}</strong>
                <Badge tone={v.problem ? "muted" : "ok"}>{v.problem ? (v.status === "off" ? s("Đã tắt", "Off") : s("Không dùng được nữa", "Ended")) : s("Đang chạy", "On")}</Badge>
              </div>
              <p>{v.offer}, {v.terms}</p>
              <p className="shop-muted">{s("Đã dùng", "Used")} {v.uses}{v.max_uses ? `/${v.max_uses}` : ""} · {s("đã giảm", "discounts")} {money(v.discount)} · {s("thu về", "revenue")} {money(v.revenue)}{v.pending ? ` · ${s("đơn chưa xong", "open orders")} ${money(v.pending)}` : ""}{v.listed ? "" : s(" · mã riêng", " · private code")}</p>
              <div className="crm-row">
                <button type="button" className="btn btn-secondary btn-sm" onClick={() => void navigator.clipboard?.writeText(v.link).then(() => setCopied(v.id), () => setMsg({ kind: "error", text: v.link }))}>{copied === v.id ? s("Đã chép", "Copied") : s("Chép link gửi khách", "Copy link")}</button>
                <a className="shop-link" href={v.link} target="_blank" rel="noreferrer">{s("Xem trang voucher", "Open page")}</a>
                {v.status === "active"
                  ? <Remove s={s} busy={busy} label={s("Tắt mã", "Turn off")} onYes={() => act(() => api(`${base}/vouchers/${v.id}`, { method: "PATCH", json: { status: "off" } })).then(list.reload)} />
                  : <button type="button" className="shop-link" disabled={busy} onClick={() => act(() => api(`${base}/vouchers/${v.id}`, { method: "PATCH", json: { status: "active" } })).then(list.reload)}>{s("Bật lại", "Turn on")}</button>}
              </div>
            </li>
          ))}
        </ul>
      </Card>
      <Card title={s("Trừ mã cho đơn tại quầy", "Use a code on an order")}>
        <p className="shop-muted">{s("Khách nhắn tin thì Nana tự trừ. Ô này dành cho đơn anh/chị tự nhập.", "Nana does this in chats. Use this for orders you typed in yourself.")}</p>
        <form className="crm-row" onSubmit={(e) => { e.preventDefault(); void act(async () => { const out = await api<{ reply: string }>(`${base}/apply`, { method: "POST", json: { order_id: Number(order.id), code: order.code } }); setOrder({ id: "", code: "" }); list.reload(); setTimeout(() => setMsg({ kind: "ok", text: out.reply })); }); }}>
          <input aria-label={s("Số đơn", "Order number")} type="number" min={1} value={order.id} onChange={(e) => setOrder({ ...order, id: e.target.value })} placeholder={s("Số đơn", "Order number")} />
          <input aria-label={s("Mã voucher", "Code")} value={order.code} maxLength={20} onChange={(e) => setOrder({ ...order, code: e.target.value })} placeholder={s("Mã voucher", "Code")} />
          <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !order.id || !order.code.trim()}>{s("Trừ vào đơn", "Apply")}</button>
        </form>
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------- old customers
type Batch = { id: number; days: number; offer: string; created_at: string; customers: number; told: number; came_back: number; revenue: number; pending: number };
type Person = { voucher_id: number; name: string; phone: string; code: string; state: "used" | "told" | "waiting" | "by_hand"; detail: string; text: string };

function OldCustomers({ shop, lang }: Props) {
  const s = (vi: string, en: string) => (lang === "en" ? en : vi);
  const base = `/shops/${shop.id}/loyalty`;
  const list = useAsync(() => api<{ winbacks: Batch[]; draft: (Batch & { now: number }) | null }>(`${base}/winbacks`), [shop.id]);
  const [open, setOpen] = useState<{ id: number; people: Person[] } | null>(null);
  const [copied, setCopied] = useState(0);
  const { act, busy, notice, setMsg } = useAct();
  const show = (id: number) => act(async () => setOpen({ id, people: (await api<{ people: Person[] }>(`${base}/winbacks/${id}`)).people }));
  const draft = list.data?.draft;
  if (!list.data?.winbacks.length && !draft) return list.error ? <Notice kind="error">{list.error}</Notice> : null;
  const STATE: Record<Person["state"], [string, "ok" | "info" | "warn"]> = {
    used: [s("Đã quay lại mua", "Bought again"), "ok"], told: [s("Đã báo", "Told"), "info"],
    waiting: [s("Đang chờ gửi", "Waiting"), "info"], by_hand: [s("Cần gửi tay", "Send by hand"), "warn"],
  };
  const byHand = (p: Person) => navigator.clipboard?.writeText(p.text).then(() => setCopied(p.voucher_id), () => setMsg({ kind: "error", text: p.text }));

  return (
    <Card title={s("Kéo khách cũ", "Old customers")}>
      {notice}
      {draft && (
        <div className="care-preview">
          <p><strong>{s(`Chờ anh/chị bấm Gửi: ${draft.offer} cho ${draft.customers} khách ${draft.days} ngày chưa mua`, `Waiting for you: ${draft.offer} for ${draft.customers} customers who have not bought for ${draft.days} days`)}</strong></p>
          <p className="shop-muted">{s(`${draft.now} khách nhận tin ngay, số còn lại sẽ có tin soạn sẵn để gửi tay.`, `${draft.now} get a message now, the others get a text for you to send.`)}</p>
          <div className="crm-row">
            <button type="button" className="btn btn-primary btn-sm" disabled={busy || !draft.customers} onClick={() => act(() => api(`${base}/winbacks/${draft.id}/send`, { method: "POST" }), s("Đã tạo voucher và bắt đầu gửi.", "Vouchers made, sending has started.")).then(list.reload)}>{s("Gửi", "Send")}</button>
            <button type="button" className="shop-link" disabled={busy} onClick={() => act(() => api(`${base}/winbacks/${draft.id}/cancel`, { method: "POST" })).then(list.reload)}>{s("Hủy", "Cancel")}</button>
          </div>
        </div>
      )}
      <ul className="crm-cards">
        {list.data?.winbacks.map((b) => (
          <li key={b.id} className="care-item">
            <div className="crm-card-top"><strong>{b.offer}</strong><span className="shop-muted">{fmtTime(b.created_at, lang)}</span></div>
            <p className="shop-muted">{b.customers} {s("khách", "customers")} · {s("đã báo", "told")} {b.told} · {s("quay lại mua", "bought again")} {b.came_back} · {s("thu về", "revenue")} {formatMoney(b.revenue, shop.currency || "VND", lang)}{b.pending ? ` · ${s("đơn chưa xong", "open orders")} ${formatMoney(b.pending, shop.currency || "VND", lang)}` : ""}</p>
            <div className="crm-row">
              <button type="button" className="btn btn-secondary btn-sm" disabled={busy} onClick={() => (open?.id === b.id ? setOpen(null) : show(b.id))}>{open?.id === b.id ? s("Đóng danh sách", "Hide list") : s("Xem từng khách", "See customers")}</button>
              <Remove s={s} busy={busy} label={s("Dừng và tắt mã chưa dùng", "Stop and switch codes off")} onYes={() => act(() => api(`${base}/winbacks/${b.id}/cancel`, { method: "POST" })).then(list.reload)} />
            </div>
            {open?.id === b.id && open.people.map((p) => (
              <div key={p.voucher_id} className="care-item">
                <div className="crm-card-top"><strong>{p.name}{p.phone && p.phone !== p.name ? ` · ${p.phone}` : ""}</strong><Badge tone={STATE[p.state][1]}>{STATE[p.state][0]}</Badge></div>
                {p.state === "by_hand" && (
                  <>
                    <p className="care-text">{p.text}</p>
                    <div className="crm-row">
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => void byHand(p)}>{copied === p.voucher_id ? s("Đã chép", "Copied") : s("Chép tin", "Copy text")}</button>
                      {p.phone && <a className="shop-link" href={`https://zalo.me/${p.phone}`} target="_blank" rel="noreferrer">{s("Mở Zalo", "Open Zalo")}</a>}
                      <button type="button" className="shop-link" disabled={busy} onClick={() => act(() => api(`${base}/told/${p.voucher_id}`, { method: "POST" })).then(() => show(b.id))}>{s("Đã gửi rồi", "Mark as sent")}</button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ------------------------------------------------------------------------------- points
type Program = { enabled: boolean; vnd_per_point: number; point_value: number; min_redeem: number; include_past: boolean; summary: string };
type Member = { customer_id: number; name: string; phone: string; points: number };

function Points({ shop, lang }: Props) {
  const s = (vi: string, en: string) => (lang === "en" ? en : vi);
  const base = `/shops/${shop.id}/loyalty/points`;
  const got = useAsync(() => api<{ program: Program; members: Member[] }>(base), [shop.id]);
  const [draft, setDraft] = useState<Program | null>(null);
  const [change, setChange] = useState<{ id: number; points: string } | null>(null);
  const { act, busy, notice } = useAct();
  const p = draft ?? got.data?.program;
  const set = (patch: Partial<Program>) => p && setDraft({ ...p, ...patch });
  const num = (key: "vnd_per_point" | "point_value" | "min_redeem", label: string) => p && (
    <Field label={label}><input type="number" min={1} value={p[key]} onChange={(e) => set({ [key]: Number(e.target.value) })} /></Field>
  );

  return (
    <div className="shop-stack">
      {notice}
      <Card title={s("Chương trình tích điểm", "Points program")}>
        <p className="shop-muted">{s("Đơn chuyển sang Hoàn thành thì khách được cộng điểm, hủy đơn thì trừ lại. Khách nhắn «xem điểm» hoặc «đổi điểm», Nana trả lời và tạo voucher. Đơn trên sàn không tính.", "Customers earn points when an order is completed and lose them if it is canceled. They ask Nana for their balance or swap points for a voucher in chat. Marketplace orders do not count.")}</p>
        {got.error && <Notice kind="error">{got.error}</Notice>}
        {p && (
          <form className="care-form" onSubmit={(e) => { e.preventDefault(); void act(() => api(base, { method: "PUT", json: p }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) { setDraft(null); got.reload(); } }); }}>
            <Check on={p.enabled} set={(enabled) => set({ enabled })}><strong>{s("Bật tích điểm", "Points are on")}</strong></Check>
            <div className="shop-form-grid">
              {num("vnd_per_point", s("Mua bao nhiêu tiền được 1 điểm (đ)", "Spend for 1 point"))}
              {num("point_value", s("1 điểm đổi được bao nhiêu (đ)", "Value of 1 point"))}
              {num("min_redeem", s("Đổi từ bao nhiêu điểm", "Smallest exchange"))}
            </div>
            <p className="shop-muted">{s("Khách được hoàn lại", "Customers get back")} {((p.point_value * 100) / Math.max(p.vnd_per_point, 1)).toFixed(1)}%</p>
            <Check on={p.include_past} set={(include_past) => set({ include_past })}>{s("Tính cả các đơn đã hoàn thành trước khi bật", "Also count orders completed before it was turned on")}</Check>
            <button type="submit" className="btn btn-primary" disabled={busy || !draft}>{s("Lưu", "Save")}</button>
          </form>
        )}
      </Card>
      <Card title={s("Điểm của khách", "Customers")}>
        {got.data?.members.length === 0 && <p className="shop-muted">{s("Chưa có khách nào có điểm.", "Nobody has points yet.")}</p>}
        <ul className="crm-cards">
          {got.data?.members.map((m) => (
            <li key={m.customer_id} className="care-item">
              <div className="crm-card-top"><strong>{m.name}{m.phone && m.phone !== m.name ? ` · ${m.phone}` : ""}</strong><span>{m.points} {s("điểm", "points")}</span></div>
              {change?.id === m.customer_id ? (
                <form className="crm-row" onSubmit={(e) => { e.preventDefault(); void act(() => api(`${base}/${m.customer_id}`, { method: "POST", json: { points: Number(change.points) } }), s("Đã chỉnh điểm.", "Points changed.")).then((ok) => { if (ok) { setChange(null); got.reload(); } }); }}>
                  <input type="number" aria-label={s("Số điểm cộng hoặc trừ", "Points to add or take")} value={change.points} onChange={(e) => setChange({ ...change, points: e.target.value })} placeholder={s("50 để cộng, -50 để trừ", "50 to add, -50 to take")} />
                  <button type="submit" className="btn btn-primary btn-sm" disabled={busy || !Number(change.points)}>{s("Lưu", "Save")}</button>
                  <button type="button" className="shop-link" onClick={() => setChange(null)}>{s("Hủy", "Cancel")}</button>
                </form>
              ) : <button type="button" className="shop-link" onClick={() => setChange({ id: m.customer_id, points: "" })}>{s("Cộng hoặc trừ điểm", "Add or take points")}</button>}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

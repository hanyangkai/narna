import { useEffect, useState } from "react";
import { api, fmtTime, vnd, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";

type Topup = {
  open: boolean;
  price_per_reply: number;
  free_replies: number;
  min_amount: number;
  max_amount: number;
  packs: { amount: number; replies: number }[];
};
type Invoice = {
  ref_code: string;
  plan: string;
  plan_name: string;
  amount: number;
  replies: number;
  status: "pending" | "paid" | "expired";
  qr_url: string;
  bank_id: string;
  account_no: string;
  account_name: string;
  created_at: string | null;
  expires_at: string | null;
  paid_at: string | null;
};

export default function BillingTab({ shop, overview, reloadOverview, lang = "en" }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void; lang?: Lang }) {
  const en = lang === "en";
  const n = (value: number) => value.toLocaleString(en ? "en-US" : "vi-VN");
  const pricing = useAsync(() => api<{ topup: Topup }>(`/plans`), []);
  const history = useAsync(() => api<{ invoices: Invoice[] }>(`/shops/${shop.id}/billing/invoices`), [shop.id]);
  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [custom, setCustom] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const reloadHistory = history.reload;

  useEffect(() => {
    if (!invoice || invoice.status !== "pending") return;
    const id = window.setInterval(async () => {
      try {
        const r = await api<{ invoice: Invoice }>(`/shops/${shop.id}/billing/invoices/${invoice.ref_code}`);
        if (r.invoice.status !== "pending") {
          setInvoice(r.invoice);
          reloadOverview();
          reloadHistory();
        }
      } catch {
        /* transient; keep polling */
      }
    }, 4000);
    return () => window.clearInterval(id);
  }, [invoice, shop.id, reloadOverview, reloadHistory]);

  const topUp = async (amount: number) => {
    setBusy(true);
    setError(null);
    try {
      setInvoice((await api<{ invoice: Invoice }>(`/shops/${shop.id}/billing/invoices`, { method: "POST", json: { plan: "topup", amount } })).invoice);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const copy = async (text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };

  const q = overview.quota;
  const topup = pricing.data?.topup;
  const customAmount = Number(custom.replace(/\D/g, ""));
  const customOk = !!topup && customAmount >= topup.min_amount && customAmount <= topup.max_amount && customAmount % topup.price_per_reply === 0;
  const oldPlan = ["pro", "pro_plus"].includes(overview.shop.effective_plan);
  const paid = (history.data?.invoices ?? []).filter((i) => i.status === "paid");

  return (
    <div className="shop-stack">
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {pricing.error && <Notice kind="error">{pricing.error}</Notice>}

      <Card title={en ? "AI messages left" : "Tin nhắn AI còn lại"}>
        <div className="shop-stat">{n(q.remaining)}</div>
        <p className="shop-muted">
          {en
            ? `${n(q.free_remaining ?? q.remaining)} free this month · ${n(q.credits ?? 0)} prepaid, no expiry · ${n(q.used)} used this month`
            : `${n(q.free_remaining ?? q.remaining)} tin tặng của tháng này · ${n(q.credits ?? 0)} tin đã nạp, không hết hạn · tháng này đã dùng ${n(q.used)} tin`}
          {en ? " · shared by every shop in your account" : " · dùng chung cho mọi shop trong tài khoản"}
        </p>
        {q.exhausted && (
          <Notice kind="error">{en ? "The bot has stopped replying because there are no messages left." : "Hết tin nhắn AI, bot đã dừng trả lời tự động."}</Notice>
        )}
        {oldPlan && (
          <p className="shop-muted">
            <Badge tone="info">{overview.plan.name}</Badge>{" "}
            {en ? "You still have your old monthly plan" : "Shop vẫn đang dùng gói tháng cũ"}
            {overview.shop.plan_expires_at ? `${en ? " until " : " đến "}${fmtTime(overview.shop.plan_expires_at, lang)}` : ""}.
          </p>
        )}
      </Card>

      {topup && !topup.open && (
        <Notice kind="info">
          {en
            ? "Top-ups are paused for now, so please do not send money yet. Your free messages work as usual, and a transfer you already made will be added once it is reconciled."
            : "Đang tạm dừng nhận nạp tin nhắn, bạn đừng chuyển tiền lúc này. Tin tặng mỗi tháng vẫn dùng bình thường. Khoản đã chuyển trước đó sẽ được cộng sau khi đối soát."}
        </Notice>
      )}

      {topup?.open && (
        <Card title={en ? "Top up" : "Nạp thêm"}>
          <p className="shop-muted">
            {en
              ? `${vnd(topup.price_per_reply)} for each AI message. No monthly fee. The first top-up opens every feature.`
              : `${vnd(topup.price_per_reply)} mỗi tin nhắn AI, không có phí tháng. Nạp lần đầu là mở mọi tính năng.`}
          </p>
          <div className="shop-packs">
            {topup.packs.map((p) => (
              <button key={p.amount} type="button" className="shop-pack" disabled={busy} onClick={() => topUp(p.amount)}>
                <strong>{vnd(p.amount)}</strong>
                <span>{en ? `${n(p.replies)} messages` : `${n(p.replies)} tin`}</span>
              </button>
            ))}
          </div>
          <form
            className="shop-pack-custom"
            onSubmit={(e) => {
              e.preventDefault();
              if (customOk && !busy) topUp(customAmount);
            }}
          >
            <label className="shop-field">
              <span className="shop-field-label">{en ? "Another amount (VND)" : "Số tiền khác (đồng)"}</span>
              <input
                inputMode="numeric"
                value={custom}
                placeholder="200.000"
                onChange={(e) => {
                  const digits = e.target.value.replace(/\D/g, "").slice(0, 9);
                  setCustom(digits ? Number(digits).toLocaleString("vi-VN") : "");
                }}
              />
            </label>
            <button type="submit" className="btn btn-secondary" disabled={!customOk || busy}>
              {customOk ? (en ? `Get ${n(customAmount / topup.price_per_reply)} messages` : `Nạp ${n(customAmount / topup.price_per_reply)} tin`) : en ? "Top up" : "Nạp"}
            </button>
          </form>
          {custom && !customOk && (
            <p className="shop-muted">
              {en ? `From ${vnd(topup.min_amount)} to ${vnd(topup.max_amount)}, in steps of ${vnd(topup.price_per_reply)}.` : `Nạp từ ${vnd(topup.min_amount)} đến ${vnd(topup.max_amount)}, chẵn ${vnd(topup.price_per_reply)}.`}
            </p>
          )}
        </Card>
      )}

      {invoice && (
        <Card title={invoice.status === "paid" ? (en ? "Top-up done" : "Đã nạp xong") : en ? `Pay ${vnd(invoice.amount)} for ${n(invoice.replies)} messages` : `Chuyển ${vnd(invoice.amount)} để nhận ${n(invoice.replies)} tin`}>
          {invoice.status === "paid" ? (
            <Notice kind="ok">{en ? `Payment of ${vnd(invoice.amount)} received. ${n(invoice.replies)} messages added.` : `Đã nhận ${vnd(invoice.amount)} và cộng ${n(invoice.replies)} tin nhắn AI.`}</Notice>
          ) : (
            <div className="shop-pay">
              {invoice.qr_url ? <img src={invoice.qr_url} alt={en ? `VietQR code for ${vnd(invoice.amount)}` : `Mã VietQR thanh toán ${vnd(invoice.amount)}`} width={260} height={260} /> : <p className="shop-muted">{en ? "No receiving account is configured." : "Chưa cấu hình tài khoản nhận tiền."}</p>}
              <dl className="shop-pay-info">
                <dt>{en ? "Amount (transfer exactly this)" : "Số tiền (chuyển đúng số này)"}</dt>
                <dd>{vnd(invoice.amount)}</dd>
                <dt>{en ? "Transfer note (required)" : "Nội dung chuyển khoản (bắt buộc)"}</dt>
                <dd>
                  <code>{invoice.ref_code}</code>{" "}
                  <button type="button" className="shop-link" onClick={() => copy(invoice.ref_code)}>
                    {copied ? (en ? "Copied" : "Đã chép") : en ? "Copy" : "Sao chép"}
                  </button>
                </dd>
                <dt>{en ? "Bank / account number" : "Ngân hàng / Số tài khoản"}</dt>
                <dd>
                  {invoice.bank_id} · {invoice.account_no}
                </dd>
                <dt>{en ? "Account name" : "Chủ tài khoản"}</dt>
                <dd>{invoice.account_name}</dd>
              </dl>
              <p className="shop-muted shop-polling" aria-live="polite">
                {en ? "Waiting for payment. This page updates when the transfer arrives, usually within a minute." : "Đang chờ thanh toán. Trang tự cập nhật khi nhận được tiền, thường dưới 1 phút."}
              </p>
            </div>
          )}
        </Card>
      )}

      {paid.length > 0 && (
        <Card title={en ? "Past top-ups" : "Lịch sử nạp"}>
          <ul className="shop-list">
            {paid.map((i) => (
              <li key={i.ref_code}>
                <span>{i.paid_at ? fmtTime(i.paid_at, lang) : i.ref_code}</span>
                <span>
                  {vnd(i.amount)} · {i.plan === "topup" ? (en ? `${n(i.replies)} messages` : `${n(i.replies)} tin`) : i.plan_name}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

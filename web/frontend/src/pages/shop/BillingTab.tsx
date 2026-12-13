import { useEffect, useState } from "react";
import { api, fmtTime, vnd, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Plan = { key: string; name: string; price_vnd: number; max_pages: number; monthly_replies: number; perks: string[] };
type Invoice = {
  ref_code: string;
  plan: string;
  plan_name: string;
  amount: number;
  status: "pending" | "paid" | "expired";
  qr_url: string;
  bank_id: string;
  account_no: string;
  account_name: string;
  expires_at: string | null;
  paid_at: string | null;
};

export default function BillingTab({ shop, overview, reloadOverview }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void }) {
  const plans = useAsync(() => api<{ plans: Plan[] }>(`/plans`), []);
  const [invoice, setInvoice] = useState<Invoice | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  // Poll the invoice until the SePay/Casso webhook marks it paid.
  useEffect(() => {
    if (!invoice || invoice.status !== "pending") return;
    const id = window.setInterval(async () => {
      try {
        const r = await api<{ invoice: Invoice }>(`/shops/${shop.id}/billing/invoices/${invoice.ref_code}`);
        if (r.invoice.status !== "pending") {
          setInvoice(r.invoice);
          reloadOverview();
        }
      } catch {
        /* transient; keep polling */
      }
    }, 4000);
    return () => window.clearInterval(id);
  }, [invoice, shop.id, reloadOverview]);

  const upgrade = async (plan: string) => {
    setBusy(true);
    setError(null);
    try {
      setInvoice((await api<{ invoice: Invoice }>(`/shops/${shop.id}/billing/invoices`, { method: "POST", json: { plan } })).invoice);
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

  const current = overview.shop.effective_plan;
  return (
    <div className="shop-stack">
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-plans">
        {plans.data?.plans.map((p) => (
          <Card key={p.key} className={`shop-plan ${p.key === current ? "shop-plan-current" : ""}`} title={p.name}>
            <div className="shop-price">
              {p.price_vnd ? vnd(p.price_vnd) : "0đ"}
              <small>/tháng</small>
            </div>
            <ul className="shop-ticks">
              {p.perks.map((x) => (
                <li key={x}>{x}</li>
              ))}
            </ul>
            {p.key === current ? (
              <Badge tone="ok">Gói hiện tại{overview.shop.plan_expires_at ? ` · hết hạn ${fmtTime(overview.shop.plan_expires_at)}` : ""}</Badge>
            ) : p.price_vnd > 0 ? (
              <button type="button" className="btn btn-primary" disabled={busy} onClick={() => upgrade(p.key)}>
                Nâng cấp {p.name}
              </button>
            ) : null}
          </Card>
        ))}
      </div>

      {invoice && (
        <Card title={`Thanh toán gói ${invoice.plan_name}`}>
          {invoice.status === "paid" ? (
            <Notice kind="ok">✅ Đã nhận thanh toán {vnd(invoice.amount)} — gói {invoice.plan_name} đã được kích hoạt, hạn mức tin nhắn đã cập nhật.</Notice>
          ) : (
            <div className="shop-pay">
              {invoice.qr_url ? <img src={invoice.qr_url} alt={`Mã VietQR thanh toán ${vnd(invoice.amount)}`} width={260} height={260} /> : <p className="shop-muted">Chưa cấu hình tài khoản nhận tiền.</p>}
              <dl className="shop-pay-info">
                <dt>Số tiền</dt>
                <dd>{vnd(invoice.amount)}</dd>
                <dt>Nội dung chuyển khoản (bắt buộc)</dt>
                <dd>
                  <code>{invoice.ref_code}</code>{" "}
                  <button type="button" className="shop-link" onClick={() => copy(invoice.ref_code)}>
                    {copied ? "Đã chép" : "Sao chép"}
                  </button>
                </dd>
                <dt>Ngân hàng / Số tài khoản</dt>
                <dd>
                  {invoice.bank_id} · {invoice.account_no}
                </dd>
                <dt>Chủ tài khoản</dt>
                <dd>{invoice.account_name}</dd>
              </dl>
              <p className="shop-muted shop-polling" aria-live="polite">
                ⏳ Đang chờ thanh toán — trang sẽ tự cập nhật khi nhận được tiền (thường dưới 1 phút).
              </p>
            </div>
          )}
        </Card>
      )}
    </div>
  );
}

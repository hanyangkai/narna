import { useEffect, useState } from "react";
import { api, fmtTime, hasQuotaWindow, usd, usageTone, vnd, type Overview, type PlansCatalogue, type QuotaWindow, type ShopPlan, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync, type Lang } from "./ui";

type Invoice = {
  ref_code: string;
  plan: string;
  plan_name: string;
  period: string;
  amount: number;
  amount_usd_cents: number;
  amount_usd: number;
  usd_vnd_rate: number;
  status: "pending" | "paid" | "expired";
  qr_url: string;
  bank_id: string;
  account_no: string;
  account_name: string;
  created_at: string | null;
  expires_at: string | null;
  paid_at: string | null;
};

function barLabel(kind: "session" | "week", window: QuotaWindow, lang: Lang): string {
  const en = lang === "en";
  const pct = Math.round(window.percent);
  const when = fmtTime(window.reset_at, lang);
  if (kind === "session") {
    return en ? `Current session: ${pct}% — resets at ${when}` : `Phiên hiện tại: ${pct}% — làm mới lúc ${when}`;
  }
  return en ? `This week: ${pct}% — resets ${when}` : `Tuần này: ${pct}% — làm mới ${when}`;
}

function UsageBar({ kind, window, lang }: { kind: "session" | "week"; window: QuotaWindow; lang: Lang }) {
  const tone = usageTone(window.percent);
  const pct = Math.min(window.percent, 100);
  return (
    <div>
      <div className="shop-quota-nums">
        <span>{barLabel(kind, window, lang)}</span>
        <Badge tone={tone}>{Math.round(window.percent)}%</Badge>
      </div>
      <div className="shop-bar" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label={barLabel(kind, window, lang)}>
        <div className={`shop-bar-fill shop-bar-${tone}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function periodLabel(period: string, lang: Lang): string {
  const en = lang === "en";
  if (period === "year") return en ? "yearly" : "theo năm";
  if (period === "extra") return en ? "extra usage" : "hạn mức thêm";
  return en ? "monthly" : "theo tháng";
}

export default function BillingTab({ shop, overview, reloadOverview, lang = "en" }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void; lang?: Lang }) {
  const en = lang === "en";
  const pricing = useAsync(() => api<PlansCatalogue>(`/plans`), []);
  const history = useAsync(() => api<{ invoices: Invoice[] }>(`/shops/${shop.id}/billing/invoices`), [shop.id]);
  const [period, setPeriod] = useState<"month" | "year">("month");
  const [invoice, setInvoice] = useState<Invoice | null>(null);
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

  const checkout = async (plan: string) => {
    setBusy(true);
    setError(null);
    try {
      setInvoice((await api<{ invoice: Invoice }>(`/shops/${shop.id}/billing/invoices`, { method: "POST", json: { plan, period } })).invoice);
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
  const session = hasQuotaWindow(q.session) ? q.session : null;
  const week = hasQuotaWindow(q.week) ? q.week : null;
  const catalogue = pricing.data;
  const paymentsOpen = !!catalogue?.payments_open;
  const currentKey = overview.shop.effective_plan || overview.plan.key;
  const renewal = q.renewal_at || overview.shop.plan_expires_at;
  const paid = (history.data?.invoices ?? []).filter((i) => i.status === "paid");
  const plans = catalogue?.plans ?? [];
  const yearlyMonths = catalogue?.yearly_months_charged ?? 10;

  const planPrice = (p: ShopPlan) => (period === "year" ? p.price_usd_year : p.price_usd_month);

  return (
    <div className="shop-stack">
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {pricing.error && <Notice kind="error">{pricing.error}</Notice>}

      <Card title={en ? "Your plan and usage" : "Gói và hạn mức của bạn"}>
        <p>
          <Badge tone="info">{overview.plan.name}</Badge>
          {overview.shop.is_trial ? <>{" "}<Badge tone="warn">{en ? "Trial" : "Dùng thử"}</Badge></> : null}
          {renewal
            ? (en ? ` · renews ${fmtTime(renewal, lang)}` : ` · gia hạn ${fmtTime(renewal, lang)}`)
            : (en ? " · no renewal date" : " · chưa có ngày gia hạn")}
        </p>
        {catalogue?.trial_days && overview.shop.is_trial ? (
          <p className="shop-muted">
            {en
              ? `You are on a ${catalogue.trial_days}-day Pro trial. Upgrade whenever you are ready — Nana keeps helping you after the trial if you pick a paid plan.`
              : `Bạn đang dùng thử Pro ${catalogue.trial_days} ngày. Nâng cấp khi bạn sẵn sàng — Nana tiếp tục giúp bạn sau dùng thử nếu bạn chọn gói trả phí.`}
          </p>
        ) : null}
        {session && week ? (
          <>
            <UsageBar kind="session" window={session} lang={lang} />
            <UsageBar kind="week" window={week} lang={lang} />
          </>
        ) : (
          <p className="shop-muted">
            {en
              ? `Usage ${Math.round(q.percent)}%${q.exhausted ? " — automatic replies paused" : ""}.`
              : `Hạn mức ${Math.round(q.percent)}%${q.exhausted ? " — bot đã tạm dừng trả lời tự động" : ""}.`}
          </p>
        )}
        <p className="shop-muted">
          {en ? "Usage is shared by every shop in your account." : "Hạn mức dùng chung cho mọi shop trong tài khoản của bạn."}
          {q.has_extra && week ? (en ? " Extra usage is active this week." : " Tuần này bạn đang có hạn mức thêm.") : ""}
        </p>
        {q.exhausted && session && week && (
          <Notice kind="error">{en ? "The bot has paused automatic replies because this session or week is used up. It resumes when the bar resets, or sooner if you upgrade." : "Hết hạn mức phiên hoặc tuần, bot đã tạm dừng trả lời tự động. Hạn mức làm mới theo lịch, hoặc chạy lại sớm hơn khi bạn nâng cấp."}</Notice>
        )}
        {q.warned && !q.exhausted && week && (
          <Notice kind="info">{en ? "You are nearing this week's usage. Upgrade if you want Nana to keep answering without a pause." : "Bạn sắp hết hạn mức tuần này. Nâng cấp nếu muốn Nana tiếp tục trả lời giúp bạn."}</Notice>
        )}
      </Card>

      {catalogue?.fx_required && (
        <Notice kind="error">
          {en
            ? "Checkout is blocked: an admin must set the USD→VND rate (admin FX setting or NANA_USD_VND_RATE) before invoices can be created."
            : "Chưa mở thanh toán: admin cần đặt tỷ giá USD→VND (cài đặt FX hoặc NANA_USD_VND_RATE) trước khi tạo hóa đơn."}
        </Notice>
      )}
      {catalogue && !paymentsOpen && !catalogue.fx_required && (
        <Notice kind="info">
          {en
            ? "VietQR checkout is paused for now, so please do not send money yet. Plan prices below stay in USD. A transfer you already made will be matched once it is reconciled."
            : "Thanh toán VietQR đang tạm dừng, bạn đừng chuyển tiền lúc này. Bảng giá bên dưới vẫn hiện bằng USD. Khoản đã chuyển trước đó sẽ được đối soát sau."}
        </Notice>
      )}

      <Card title={en ? "Plans" : "Các gói"}>
        <p className="shop-muted">
          {en
            ? `Prices are in USD. Yearly billing is ${yearlyMonths}× the monthly price. Checkout locks the VietQR amount in VND.`
            : `Giá niêm yết bằng USD. Gói năm bằng ${yearlyMonths} lần giá tháng. Khi thanh toán, Nana khóa số tiền VietQR theo VND.`}
        </p>
        <div className="shop-subtabs" role="tablist" aria-label={en ? "Billing period" : "Kỳ thanh toán"}>
          <button type="button" role="tab" aria-selected={period === "month"} className={`shop-subtab${period === "month" ? " active" : ""}`} onClick={() => setPeriod("month")}>
            {en ? "Monthly" : "Theo tháng"}
          </button>
          <button type="button" role="tab" aria-selected={period === "year"} className={`shop-subtab${period === "year" ? " active" : ""}`} onClick={() => setPeriod("year")}>
            {en ? "Yearly" : "Theo năm"}
          </button>
        </div>
        <div className="shop-packs">
          {plans.map((p) => {
            const current = p.key === currentKey && !overview.shop.is_trial;
            const paidPlan = p.key === "pro" || p.key === "business";
            const price = planPrice(p);
            return (
              <button
                key={p.key}
                type="button"
                className="shop-pack"
                disabled={busy || !paidPlan || !paymentsOpen}
                onClick={() => paidPlan && checkout(p.key)}
              >
                <strong>{p.name}</strong>
                <span>
                  {usd(price)}
                  {p.key === "free" ? (en ? " · forever" : " · mãi mãi") : period === "year" ? (en ? " / year" : " / năm") : (en ? " / month" : " / tháng")}
                </span>
                <span>{en ? `${p.max_pages} Page · ${p.max_staff} seats` : `${p.max_pages} Page · ${p.max_staff} chỗ ngồi`}</span>
                {(p.perks ?? []).slice(0, 3).map((perk) => (
                  <span key={perk}>{perk}</span>
                ))}
                <span>
                  {current
                    ? (paymentsOpen ? (en ? "Renew with VietQR" : "Gia hạn bằng VietQR") : (en ? "Current plan" : "Gói hiện tại"))
                    : !paidPlan
                      ? (en ? "Included" : "Đang dùng được")
                      : paymentsOpen
                        ? (en ? "Upgrade with VietQR" : "Nâng cấp bằng VietQR")
                        : (en ? "Checkout paused" : "Tạm dừng thanh toán")}
                </span>
              </button>
            );
          })}
        </div>
      </Card>

      {invoice && (
        <Card title={invoice.status === "paid" ? (en ? "Payment received" : "Đã nhận thanh toán") : en ? `Pay ${vnd(invoice.amount)} for ${invoice.plan_name}` : `Chuyển ${vnd(invoice.amount)} để kích hoạt ${invoice.plan_name}`}>
          {invoice.status === "paid" ? (
            <Notice kind="ok">
              {en
                ? `Receipt: ${usd(invoice.amount_usd)} (${vnd(invoice.amount)}) for ${invoice.plan_name} · ${periodLabel(invoice.period, lang)}. Reference ${invoice.ref_code}.`
                : `Biên nhận: ${usd(invoice.amount_usd)} (${vnd(invoice.amount)}) cho gói ${invoice.plan_name} · ${periodLabel(invoice.period, lang)}. Mã ${invoice.ref_code}.`}
            </Notice>
          ) : invoice.status === "expired" ? (
            <Notice kind="error">{en ? "This invoice expired. Choose a plan again to get a new VietQR code." : "Hóa đơn này đã hết hạn. Bạn chọn lại gói để nhận mã VietQR mới giúp bạn."}</Notice>
          ) : (
            <div className="shop-pay">
              {invoice.qr_url ? <img src={invoice.qr_url} alt={en ? `VietQR code for ${vnd(invoice.amount)}` : `Mã VietQR thanh toán ${vnd(invoice.amount)}`} width={260} height={260} /> : <p className="shop-muted">{en ? "No receiving account is configured." : "Chưa cấu hình tài khoản nhận tiền."}</p>}
              <dl className="shop-pay-info">
                <dt>{en ? "Plan" : "Gói"}</dt>
                <dd>{invoice.plan_name} · {periodLabel(invoice.period, lang)} · {usd(invoice.amount_usd)}</dd>
                <dt>{en ? "Amount (transfer exactly this)" : "Số tiền (chuyển đúng số này)"}</dt>
                <dd>{vnd(invoice.amount)}</dd>
                {invoice.usd_vnd_rate ? (
                  <>
                    <dt>{en ? "FX rate used" : "Tỷ giá khóa"}</dt>
                    <dd>1 USD = {invoice.usd_vnd_rate.toLocaleString(en ? "en-US" : "vi-VN")} VND</dd>
                  </>
                ) : null}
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
        <Card title={en ? "Payment history" : "Lịch sử thanh toán"}>
          <ul className="shop-list">
            {paid.map((i) => (
              <li key={i.ref_code}>
                <span>{i.paid_at ? fmtTime(i.paid_at, lang) : i.ref_code}</span>
                <span>
                  {usd(i.amount_usd)} · {vnd(i.amount)} · {i.plan_name} · {periodLabel(i.period, lang)}
                </span>
              </li>
            ))}
          </ul>
        </Card>
      )}
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { useLang } from "../../i18n";
import {
  fetchBillingEntitlements,
  fetchBillingStatus,
  fetchCryptoInvoices,
  type BillingInvoice,
  type BillingPlan,
  type BillingStatus,
} from "../../api";
import { PlanPane } from "./PlanPane";
import { nextUsageReset, planPriceUsd, usagePercent } from "./usageBilling";

function invoiceStatus(status: string, lang: string): string {
  const labels: Record<string, [string, string]> = {
    paid: ["Paid", "Đã thanh toán"],
    pending: ["Waiting", "Đang chờ"],
    expired: ["Expired", "Hết hạn"],
  };
  const pair = labels[status];
  if (!pair) return status;
  return lang === "vi" ? pair[1] : pair[0];
}

function planLabel(plan: string): string {
  if (plan === "cloud" || plan === "pro") return "Pro";
  if (plan === "team") return "Team";
  if (plan === "business") return "Business";
  return "Free";
}

function formatDay(value: Date | string, lang: string): string {
  const date = value instanceof Date ? value : new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString(lang === "vi" ? "vi-VN" : "en-US", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

export function UsageBillingPane({ apiKey, onPlan }: { apiKey: string; onPlan: (plan: string) => void }) {
  const { lang, t } = useLang();
  const [tab, setTab] = useState<"overview" | "billing">("overview");
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<BillingPlan[]>([]);
  const [invoices, setInvoices] = useState<BillingInvoice[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      fetchBillingStatus(apiKey),
      fetchBillingEntitlements(),
      fetchCryptoInvoices(apiKey),
    ]).then(([row, entitlements, rows]) => {
      if (cancelled) return;
      setStatus(row);
      onPlan(row.plan);
      setPlans(entitlements.plans);
      setInvoices(rows);
    }).catch((err) => {
      if (!cancelled) setError(err instanceof Error ? err.message : String(err));
    });
    return () => { cancelled = true; };
  }, [apiKey, onPlan]);

  const prices = useMemo(() => Object.fromEntries(plans.map((plan) => [plan.plan, plan.usd])), [plans]);
  const plan = status?.plan || "free";
  const seats = status?.seatCount || 1;
  const price = planPriceUsd(plan, seats, prices);
  const resetAt = nextUsageReset();

  const meters = [
    { id: "turns" as const, label: t("billing.turns"), used: status?.agentTurnsInPeriod || 0, limit: status?.agentTurnsHardCap ?? null },
    { id: "adqa" as const, label: t("billing.adqa"), used: status?.adqaChecksInPeriod || 0, limit: status?.adqaHardCap ?? null },
    { id: "events" as const, label: t("billing.events"), used: status?.eventsInPeriod || 0, limit: status?.eventsLimit ?? null },
    { id: "gu" as const, label: t("billing.gu"), used: status?.guInPeriod || 0, limit: status?.guLimit ?? null },
  ];

  return (
    <div className="app-usage-billing">
      <header className="app-usage-head">
        <h1>{t("billing.title")}</h1>
        <p className="app-muted">{t("billing.lead")}</p>
      </header>
      <div className="app-usage-tabs" role="tablist" aria-label={t("billing.title")}>
        <button type="button" role="tab" aria-selected={tab === "overview"} className={tab === "overview" ? "active" : undefined} onClick={() => setTab("overview")}>{t("billing.overview")}</button>
        <button type="button" role="tab" aria-selected={tab === "billing"} className={tab === "billing" ? "active" : undefined} onClick={() => setTab("billing")}>{t("billing.billing")}</button>
      </div>
      {error && <p className="app-error">{error}</p>}
      {tab === "overview" && !status && !error && <p className="app-muted">{t("billing.loading")}</p>}
      {tab === "overview" && status && (
        <section className="app-usage-overview">
          <div className="app-usage-plan">
            <p><strong>{planLabel(plan)}</strong>{price > 0 ? ` · $${price}${t("plan.perMonth")}` : ` · ${t("plan.free")}`}</p>
            {status?.email && <p className="app-muted">{status.email}</p>}
            {plan === "team" && <p className="app-muted">{seats} {t("plan.seats")}</p>}
            {status?.planExpiresAt && <p className="app-muted">{t("billing.planEnds")} {formatDay(status.planExpiresAt, lang)}</p>}
          </div>
          <div className="app-usage-meters">
            {meters.map((meter) => {
              const percent = usagePercent(meter.used, meter.limit);
              return (
                <div key={meter.id} className="app-usage-meter">
                  <div className="app-usage-meter-row">
                    <span>{percent == null ? `${t("billing.unlimited")} · ${meter.label}` : `${percent}% ${meter.label}`}</span>
                    <span className="app-muted">{meter.limit == null ? `${meter.used}` : `${meter.used} / ${meter.limit}`}</span>
                  </div>
                  <div className="app-usage-bar" aria-hidden="true">
                    <span style={{ width: `${percent ?? 0}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
          <p className="app-muted">{t("billing.resets")} {formatDay(resetAt, lang)} (UTC)</p>
        </section>
      )}
      {tab === "billing" && (
        <section className="app-usage-pay">
          <div className="app-settings-card">
            <p><strong>{t("billing.payment")}</strong></p>
            <p className="app-muted">{t("billing.paymentLead")}</p>
          </div>
          <PlanPane apiKey={apiKey} onPlan={onPlan} />
          <div className="app-settings-card app-usage-invoices">
            <p><strong>{t("billing.invoices")}</strong></p>
            {invoices.length === 0 ? <p className="app-muted">{t("billing.noInvoices")}</p> : (
              <ul>
                {invoices.map((invoice) => (
                  <li key={invoice.invoiceId}>
                    <span>{planLabel(invoice.plan)} · {invoice.expectedAmount} {invoice.asset.toUpperCase()} · {invoice.network}</span>
                    <span className="app-muted">{invoiceStatus(invoice.status, lang)}{invoice.createdAt ? ` · ${formatDay(invoice.createdAt, lang)}` : ""}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </section>
      )}
    </div>
  );
}

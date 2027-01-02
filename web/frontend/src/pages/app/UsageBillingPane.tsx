import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLang } from "../../i18n";
import {
  cancelBillingPlan,
  downloadInvoiceReceipt,
  fetchBillingEntitlements,
  fetchBillingStatus,
  fetchCryptoInvoices,
  fetchCryptoNetworks,
  resumeBillingPlan,
  saveBillingProfile,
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

function formatCount(value: number, lang: string): string {
  return value.toLocaleString(lang === "vi" ? "vi-VN" : "en-US");
}

function shortTx(hash: string): string {
  return hash.length > 14 ? `${hash.slice(0, 6)}…${hash.slice(-4)}` : hash;
}

export function UsageBillingPane({ apiKey, onPlan }: { apiKey: string; onPlan: (plan: string) => void }) {
  const { lang, t } = useLang();
  const [tab, setTab] = useState<"overview" | "billing">("overview");
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<BillingPlan[]>([]);
  const [invoices, setInvoices] = useState<BillingInvoice[]>([]);
  const [networks, setNetworks] = useState<Array<{ id: string; name: string }>>([]);
  const [filter, setFilter] = useState("all");
  const [billingName, setBillingName] = useState("");
  const [billingAddress, setBillingAddress] = useState("");
  const [billingTaxId, setBillingTaxId] = useState("");
  const [payAsset, setPayAsset] = useState<"usdc" | "usdt">("usdc");
  const [payNetwork, setPayNetwork] = useState("base");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const statusSeq = useRef(0);

  const hydrateForm = useCallback((row: BillingStatus) => {
    setBillingName(row.billingName || "");
    setBillingAddress(row.billingAddress || "");
    setBillingTaxId(row.billingTaxId || "");
    setPayAsset(row.payAsset === "usdt" ? "usdt" : "usdc");
    setPayNetwork(row.payNetwork || "base");
  }, []);

  const applyStatus = useCallback((row: BillingStatus, seq: number) => {
    if (seq !== statusSeq.current) return;
    setStatus(row);
    onPlan(row.plan);
  }, [onPlan]);

  const reload = useCallback(() => {
    const seq = ++statusSeq.current;
    Promise.all([
      fetchBillingStatus(apiKey),
      fetchCryptoInvoices(apiKey),
    ]).then(([row, rows]) => {
      applyStatus(row, seq);
      if (seq === statusSeq.current) setInvoices(rows);
    }).catch((err) => setError(err instanceof Error ? err.message : String(err)));
  }, [apiKey, applyStatus]);

  const onPlanChanged = useCallback((next: string) => {
    onPlan(next);
    reload();
  }, [onPlan, reload]);

  useEffect(() => {
    let cancelled = false;
    const seq = statusSeq.current;
    Promise.all([
      fetchBillingStatus(apiKey),
      fetchBillingEntitlements(),
      fetchCryptoInvoices(apiKey),
      fetchCryptoNetworks(),
    ]).then(([row, entitlements, rows, nets]) => {
      if (cancelled) return;
      applyStatus(row, seq);
      if (seq !== statusSeq.current) return;
      hydrateForm(row);
      setPlans(entitlements.plans);
      setInvoices(rows);
      setNetworks(nets.map((net) => ({ id: net.id, name: net.name })));
    }).catch((err) => {
      if (!cancelled) setError(err instanceof Error ? err.message : String(err));
    });
    return () => { cancelled = true; };
  }, [apiKey, applyStatus, hydrateForm]);

  const prices = useMemo(() => Object.fromEntries(plans.map((plan) => [plan.plan, plan.usd])), [plans]);
  const plan = status?.plan || "free";
  const paid = plan !== "free";
  const seats = status?.seatCount || 1;
  const price = planPriceUsd(plan, seats, prices);
  const resetAt = nextUsageReset();
  const visibleInvoices = invoices.filter((invoice) => filter === "all" || invoice.status === filter);
  const networkName = (id: string | null | undefined) => networks.find((row) => row.id === id)?.name || id || "Base";

  const meters = [
    { id: "turns" as const, label: t("billing.turns"), used: status?.agentTurnsInPeriod || 0, limit: status?.agentTurnsHardCap ?? null },
    { id: "adqa" as const, label: t("billing.adqa"), used: status?.adqaChecksInPeriod || 0, limit: status?.adqaHardCap ?? null },
    { id: "events" as const, label: t("billing.events"), used: status?.eventsInPeriod || 0, limit: status?.eventsLimit ?? null },
    { id: "gu" as const, label: t("billing.gu"), used: status?.guInPeriod || 0, limit: status?.guLimit ?? null },
  ];

  const run = async (action: () => Promise<BillingStatus>) => {
    setBusy(true);
    setError(null);
    try {
      const seq = ++statusSeq.current;
      applyStatus(await action(), seq);
      setConfirmCancel(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const saveDetails = async () => {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const seq = ++statusSeq.current;
      const row = await saveBillingProfile(apiKey, { billingName, billingAddress, billingTaxId, payAsset, payNetwork });
      applyStatus(row, seq);
      if (seq === statusSeq.current) hydrateForm(row);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const download = async (invoiceId: string) => {
    try {
      const text = await downloadInvoiceReceipt(apiKey, invoiceId);
      const blob = new Blob([text], { type: "text/plain" });
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = `${invoiceId}.txt`;
      link.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="app-usage-billing">
      <header className="app-usage-head">
        <h1>{t("billing.title")}</h1>
        <p className="app-muted">{t("billing.lead")}</p>
      </header>
      <div className="app-usage-tabs" role="tablist" aria-label={t("billing.title")}>
        <button type="button" role="tab" aria-selected={tab === "overview"} className={tab === "overview" ? "active" : undefined} onClick={() => setTab("overview")}>{t("billing.overview")}</button>
        <button type="button" role="tab" aria-selected={tab === "billing"} className={tab === "billing" ? "active" : undefined} onClick={() => { setTab("billing"); reload(); }}>{t("billing.billing")}</button>
      </div>
      {error && <p className="app-error">{error}</p>}
      {tab === "overview" && !status && !error && <p className="app-muted">{t("billing.loading")}</p>}
      {tab === "overview" && status && (
        <section className="app-usage-overview">
          <div className="app-usage-card app-usage-plan">
            <div className="app-usage-plan-row">
              <div>
                <p className="app-usage-kicker">{t("settings.accountPlan")}</p>
                <p className="app-usage-plan-name">{planLabel(plan)}<span>{price > 0 ? `$${price}${t("plan.perMonth")}` : t("plan.free")}</span></p>
              </div>
              {status.cancelAtPeriodEnd && <span className="app-usage-badge">{t("billing.canceling")}</span>}
            </div>
            {status.email && <p className="app-muted">{status.email}</p>}
            {plan === "team" && <p className="app-muted">{seats} {t("plan.seats")}</p>}
            {status.planExpiresAt && (
              <p className="app-muted">
                {status.cancelAtPeriodEnd ? t("billing.planEnds") : t("billing.planRenews")} {formatDay(status.planExpiresAt, lang)}
              </p>
            )}
            {paid && <p className="app-muted">{t("billing.renewLead")}</p>}
            {paid && (
              <div className="app-usage-actions">
                {status.cancelAtPeriodEnd ? (
                  <button type="button" className="app-card-action app-card-action-primary" disabled={busy} onClick={() => void run(() => resumeBillingPlan(apiKey))}>{t("billing.keep")}</button>
                ) : confirmCancel ? (
                  <>
                    <button type="button" className="app-card-action" disabled={busy} onClick={() => void run(() => cancelBillingPlan(apiKey))}>{t("billing.cancel")}</button>
                    <button type="button" className="app-card-action app-card-action-primary" disabled={busy} onClick={() => setConfirmCancel(false)}>{t("billing.keep")}</button>
                  </>
                ) : (
                  <button type="button" className="app-card-action" disabled={busy} onClick={() => setConfirmCancel(true)}>{t("billing.cancel")}</button>
                )}
                <button type="button" className="app-card-action app-card-action-primary" onClick={() => { setTab("billing"); reload(); }}>{t("billing.renew")}</button>
              </div>
            )}
            {confirmCancel && !status.cancelAtPeriodEnd && <p className="app-usage-note">{t("billing.cancelConfirm")}</p>}
          </div>
          <div className="app-usage-card">
            <div className="app-usage-card-head">
              <h2>{t("billing.overview")}</h2>
              <p className="app-muted">{t("billing.resets")} {formatDay(resetAt, lang)} (UTC)</p>
            </div>
            <div className="app-usage-meters">
              {meters.map((meter) => {
                const percent = usagePercent(meter.used, meter.limit);
                return (
                  <div key={meter.id} className="app-usage-meter">
                    <div className="app-usage-meter-row">
                      <span>{percent == null ? meter.label : `${percent}% ${meter.label}`}</span>
                      <span className="app-muted">{meter.limit == null ? `${formatCount(meter.used, lang)} · ${t("billing.unlimited")}` : `${formatCount(meter.used, lang)} / ${formatCount(meter.limit, lang)}`}</span>
                    </div>
                    <div className="app-usage-bar" aria-hidden="true">
                      <span style={{ width: `${percent ?? 0}%` }} />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
          <div className="app-usage-card">
            <h2>{t("billing.payment")}</h2>
            <dl className="app-usage-facts">
              <div>
                <dt>{t("billing.paymentMethod")}</dt>
                <dd>{(status.payAsset || "usdc").toUpperCase()} · {networkName(status.payNetwork)}</dd>
              </div>
              <div>
                <dt>{t("billing.lastPayment")}</dt>
                <dd>{status.lastPaymentTx ? `${(status.lastPaymentAsset || "").toUpperCase()} · ${networkName(status.lastPaymentNetwork)} · ${shortTx(status.lastPaymentTx)}` : t("billing.noPayment")}</dd>
              </div>
            </dl>
          </div>
        </section>
      )}
      {tab === "billing" && (
        <section className="app-usage-pay">
          <div className="app-usage-card app-usage-details">
            <h2>{t("billing.payment")}</h2>
            <p className="app-muted">{t("billing.paymentLead")}</p>
            <label className="app-setting">
              {t("billing.billingName")}
              <input value={billingName} onChange={(event) => setBillingName(event.target.value)} />
            </label>
            <label className="app-setting">
              {t("billing.billingAddress")}
              <input value={billingAddress} onChange={(event) => setBillingAddress(event.target.value)} />
            </label>
            <label className="app-setting">
              {t("billing.taxId")}
              <input value={billingTaxId} onChange={(event) => setBillingTaxId(event.target.value)} />
            </label>
            <div className="app-usage-pay-row">
              <label className="app-setting">
                Token
                <select value={payAsset} onChange={(event) => setPayAsset(event.target.value === "usdt" ? "usdt" : "usdc")}>
                  <option value="usdc">USDC</option>
                  <option value="usdt">USDT</option>
                </select>
              </label>
              <label className="app-setting">
                {t("plan.network")}
                <select value={payNetwork} onChange={(event) => setPayNetwork(event.target.value)}>
                  {(networks.length ? networks : [{ id: "base", name: "Base" }]).map((row) => (
                    <option key={row.id} value={row.id}>{row.name}</option>
                  ))}
                </select>
              </label>
            </div>
            <button type="button" className="app-card-action app-card-action-primary" disabled={busy} onClick={() => void saveDetails()}>{t("billing.saveDetails")}</button>
            {saved && <p className="app-muted">{t("billing.saved")}</p>}
          </div>
          <PlanPane
            key={`${status?.payAsset || "usdc"}-${status?.payNetwork || "base"}`}
            apiKey={apiKey}
            embedded
            initialNetwork={status?.payNetwork}
            initialAsset={status?.payAsset}
            onPlan={onPlanChanged}
          />
          <div className="app-usage-card app-usage-invoices">
            <div className="app-usage-card-head">
              <h2>{t("billing.invoices")}</h2>
              <div className="app-usage-filters">
                {(["all", "paid", "pending", "expired"] as const).map((value) => (
                  <button key={value} type="button" className={filter === value ? "active" : undefined} onClick={() => setFilter(value)}>
                    {t(value === "all" ? "billing.filterAll" : value === "paid" ? "billing.filterPaid" : value === "pending" ? "billing.filterPending" : "billing.filterExpired")}
                  </button>
                ))}
              </div>
            </div>
            {visibleInvoices.length === 0 ? <p className="app-muted">{t("billing.noInvoices")}</p> : (
              <ul>
                {visibleInvoices.map((invoice) => (
                  <li key={invoice.invoiceId} className="app-usage-invoice-row">
                    <span>
                      <span>{planLabel(invoice.plan)} · {invoice.expectedAmount} {invoice.asset.toUpperCase()} · {networkName(invoice.network)}</span>
                      <span className="app-muted">{invoiceStatus(invoice.status, lang)}{invoice.createdAt ? ` · ${formatDay(invoice.createdAt, lang)}` : ""}</span>
                    </span>
                    <button type="button" className="app-card-action" onClick={() => void download(invoice.invoiceId)}>{t("billing.download")}</button>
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

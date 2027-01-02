import { useEffect, useState } from "react";
import { useLang } from "../../i18n";
import PaymentQr from "../../components/PaymentQr";
import {
  checkoutCrypto,
  fetchBillingEntitlements,
  fetchBillingStatus,
  fetchCryptoNetworks,
  type BillingCryptoCheckoutResponse,
  type BillingCryptoNetwork,
  type BillingPlan,
  type BillingStatus,
} from "../../api";

const ORDER = ["free", "cloud", "team", "business"];

function planLabel(plan: string): string {
  if (plan === "cloud" || plan === "pro") return "Pro";
  if (plan === "team") return "Team";
  if (plan === "business") return "Business";
  return "Free";
}

export function PlanPane({
  apiKey,
  onPlan,
  initialNetwork,
  initialAsset,
  embedded = false,
}: {
  apiKey: string;
  onPlan: (plan: string) => void;
  initialNetwork?: string | null;
  initialAsset?: string | null;
  embedded?: boolean;
}) {
  const { lang, t } = useLang();
  const [status, setStatus] = useState<BillingStatus | null>(null);
  const [plans, setPlans] = useState<BillingPlan[]>([]);
  const [target, setTarget] = useState<"cloud" | "team" | "business" | "">("");
  const [networks, setNetworks] = useState<BillingCryptoNetwork[]>([]);
  const [network, setNetwork] = useState(initialNetwork || "base");
  const [asset, setAsset] = useState<"usdc" | "usdt">(initialAsset === "usdt" ? "usdt" : "usdc");
  const [seats, setSeats] = useState(3);
  const [checkout, setCheckout] = useState<BillingCryptoCheckoutResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const refresh = () => {
    fetchBillingStatus(apiKey).then((row) => {
      setStatus(row);
      onPlan(row.plan);
      if (row.seatCount && row.seatCount >= 3) setSeats(row.seatCount);
    }).catch((err) => setError(err instanceof Error ? err.message : String(err)));
  };

  useEffect(() => {
    refresh();
    fetchBillingEntitlements().then((body) => setPlans(body.plans)).catch(() => setPlans([]));
    fetchCryptoNetworks().then((rows) => {
      setNetworks(rows);
      if (rows[0] && !rows.some((row) => row.id === "base")) setNetwork(rows[0].id);
    }).catch(() => setNetworks([]));
  }, [apiKey]);

  useEffect(() => {
    if (!checkout) return;
    const timer = window.setInterval(() => {
      fetchBillingStatus(apiKey).then((row) => {
        setStatus(row);
        onPlan(row.plan);
        const active = row.plan === "pro" ? "cloud" : row.plan;
        if (active === target) setCheckout(null);
      }).catch(() => undefined);
    }, 4000);
    return () => window.clearInterval(timer);
  }, [apiKey, checkout, onPlan, target]);

  const startPay = async (plan: "cloud" | "team" | "business") => {
    setBusy(true);
    setError(null);
    setTarget(plan);
    try {
      const invoice = await checkoutCrypto(apiKey, plan, asset, network, plan === "team" ? seats : undefined);
      const row = await fetchBillingStatus(apiKey);
      setStatus(row);
      onPlan(row.plan);
      const active = row.plan === "pro" ? "cloud" : row.plan;
      setCheckout(active === plan ? null : invoice);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  const current = status?.plan || "free";
  const rows = ORDER.map((name) => plans.find((plan) => plan.plan === name)).filter((plan): plan is BillingPlan => Boolean(plan));

  return (
    <div className="app-plan-pane">
      {!embedded && (
        <div className="app-settings-card">
          <p><strong>{t("settings.accountPlan")}</strong> {planLabel(current)}</p>
          {status?.email && <p className="app-muted">{status.email}</p>}
          {status?.planExpiresAt && <p className="app-muted">{t("plan.ends")} {new Date(status.planExpiresAt).toLocaleDateString(lang === "vi" ? "vi-VN" : "en-US")}</p>}
          {status?.agentTurnsHardCap != null && (
            <p className="app-muted">{status.agentTurnsInPeriod || 0} / {status.agentTurnsHardCap} {t("plan.turns")}</p>
          )}
          <p className="app-muted">{t("settings.upgradeNote")}</p>
        </div>
      )}
      {error && <p className="app-error">{error}</p>}
      <div className="app-plan-grid">
        {rows.map((plan) => {
          const active = current === plan.plan || (plan.plan === "cloud" && current === "pro");
          const payable = plan.plan === "cloud" || plan.plan === "team" || plan.plan === "business";
          return (
            <article key={plan.plan} className={`app-plan-card ${plan.plan === "cloud" ? "featured" : ""}`}>
              <h3>{planLabel(plan.plan)}</h3>
              <p className="app-plan-price">{plan.usd === 0 ? t("plan.free") : `$${plan.usd}${t(plan.plan === "team" ? "plan.perSeat" : "plan.perMonth")}`}</p>
              <p className="app-muted">{plan.seats || 1} {t((plan.seats || 1) === 1 ? "plan.seat" : "plan.seats")}</p>
              {active && payable ? (
                <button type="button" className="app-card-action" disabled={busy} onClick={() => void startPay(plan.plan as "cloud" | "team" | "business")}>
                  {t("billing.renew")}
                </button>
              ) : active ? <p className="app-plan-current">{t("settings.currentPlan")}</p> : payable ? (
                <button type="button" className="app-card-action app-card-action-primary" disabled={busy} onClick={() => void startPay(plan.plan as "cloud" | "team" | "business")}>
                  {t("settings.upgrade")}
                </button>
              ) : null}
            </article>
          );
        })}
      </div>
      {target === "team" && !checkout && (
        <label className="app-setting">
          {t("plan.teamSeats")}
          <input type="number" min={3} max={50} value={seats} onChange={(event) => setSeats(Math.max(3, Math.min(50, Number(event.target.value) || 3)))} />
        </label>
      )}
      {!checkout && !embedded && (
        <div className="app-plan-pay">
          <label className="app-setting">
            {t("plan.network")}
            <select value={network} onChange={(event) => setNetwork(event.target.value)}>
              {(networks.length ? networks : [{ id: "base", name: "Base", chainId: 8453, assets: ["usdc", "usdt"], rpcConfigured: true }]).map((row) => (
                <option key={row.id} value={row.id}>{row.name}</option>
              ))}
            </select>
          </label>
          <label className="app-setting">
            Token
            <select value={asset} onChange={(event) => setAsset(event.target.value as "usdc" | "usdt")}>
              <option value="usdc">USDC</option>
              <option value="usdt">USDT</option>
            </select>
          </label>
        </div>
      )}
      {checkout && (
        <div className="app-settings-card">
          <p><strong>{t("plan.send")} {checkout.expectedAmount} {checkout.asset.toUpperCase()}</strong> {t("plan.on")} {checkout.network}</p>
          <p className="app-muted">{t("plan.invoice")}</p>
          <p className="mono">{checkout.recipientWallet}</p>
          <PaymentQr payload={checkout.qrPayload} label={`${t("plan.scan")} ${checkout.asset.toUpperCase()}`} />
          <p className="app-muted">{t("plan.waiting")} {checkout.invoiceId}</p>
        </div>
      )}
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { fetchBillingEntitlements, fetchBillingStatus, type BillingPlan } from "../api";

const ORDER = ["free", "cloud", "team", "business"];

function label(plan: string): string {
  if (plan === "cloud" || plan === "pro") return "Pro";
  if (plan === "team") return "Team";
  if (plan === "business") return "Business";
  if (plan === "free") return "Free";
  return plan;
}

export default function Upgrade() {
  const [plans, setPlans] = useState<BillingPlan[]>([]);
  const [current, setCurrent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const apiKey = typeof localStorage !== "undefined" ? localStorage.getItem("uap_api_key") || "" : "";

  useEffect(() => {
    fetchBillingEntitlements()
      .then((body) => setPlans(body.plans.filter((plan) => ORDER.includes(plan.plan))))
      .catch((err) => setError(err instanceof Error ? err.message : String(err)));
    if (apiKey) {
      fetchBillingStatus(apiKey).then((status) => setCurrent(status.plan)).catch(() => setCurrent(""));
    }
  }, [apiKey]);

  const rows = ORDER.map((name) => plans.find((plan) => plan.plan === name)).filter((plan): plan is BillingPlan => Boolean(plan));

  return (
    <div className="layout-wide checkout-page">
      <header className="page-header how-hero">
        <p className="pill-label">Plans</p>
        <h1>Upgrade NARNA</h1>
        <p className="how-hero-lead">
          Choose a workspace plan. Paid plans are activated after USDC or USDT payment is confirmed.
          Card checkout is not available on this deployment.
        </p>
      </header>
      {error && <div className="error signup-error">{error}</div>}
      {current && <p className="muted">Current plan: <strong>{label(current)}</strong></p>}
      <div className="pricing-grid">
        {rows.map((plan) => {
          const paid = plan.usd > 0;
          const active = current === plan.plan || ((plan.plan === "cloud") && (current === "pro"));
          return (
            <article key={plan.plan} className={`card ${plan.plan === "cloud" ? "featured" : ""}`}>
              <h2>{label(plan.plan)}</h2>
              <p className="price">{plan.usd === 0 ? "Free" : plan.plan === "team" ? `$${plan.usd}/seat/mo` : `$${plan.usd}/mo`}</p>
              <p className="muted">{plan.seats ? `${plan.seats} seat${plan.seats === 1 ? "" : "s"} included` : "Workspace plan"}</p>
              {plan.agentTurnsHardCap != null && <p className="muted">{plan.agentTurnsHardCap.toLocaleString()} agent turns</p>}
              {active ? (
                <p><strong>Current plan</strong></p>
              ) : paid ? (
                <Link className="btn btn-primary" to={`/checkout?plan=${encodeURIComponent(plan.plan)}`}>Upgrade</Link>
              ) : (
                <Link className="btn btn-secondary" to="/">Continue on Free</Link>
              )}
            </article>
          );
        })}
      </div>
      <p className="signup-foot" style={{ textAlign: "center" }}>
        <Link to="/">Back to NARNA</Link> · <Link to="/terms">Terms</Link> · <Link to="/privacy">Privacy</Link>
      </p>
    </div>
  );
}

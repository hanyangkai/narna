import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { claimRecovery } from "../api";

export default function Recover() {
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const token = params.get("token") || "";
  const nextShop = params.get("next") === "shop";
  const [apiKey, setApiKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(Boolean(token));

  const nextPath = params.get("next") || "";

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    claimRecovery(token)
      .then((out) => {
        setApiKey(out.apiKey);
        localStorage.setItem("uap_api_key", out.apiKey);
        const dest =
          nextShop || nextPath === "shop"
            ? "/social-business"
            : nextPath.startsWith("/") && !nextPath.startsWith("//")
              ? nextPath
              : "/app";
        navigate(dest, { replace: true });
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)))
      .finally(() => setLoading(false));
  }, [token, nextPath, nextShop, navigate]);

  if (!token) {
    return (
      <div className="layout-wide signup-page">
        <header className="page-header">
          <h1>Invalid link</h1>
          <p>
            <Link to="/account">Request a new sign-in link</Link>
          </p>
        </header>
      </div>
    );
  }

  return (
    <div className="layout-wide signup-page">
      <header className="page-header">
        <p className="pill-label">Account</p>
        <h1>{loading ? "Signing you in…" : apiKey ? "You're signed in" : "Link expired"}</h1>
      </header>

      {error && <div className="error">{error}</div>}

      {apiKey && !error && (
        <div className="card signup-card">
          <p>Opening your workspace…</p>
          <Link to="/" className="btn btn-primary">Continue</Link>
        </div>
      )}
    </div>
  );
}

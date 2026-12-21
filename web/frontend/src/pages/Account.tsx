import { FormEvent, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { loginWithPassword, requestRecovery } from "../api";

export default function Account() {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [tab, setTab] = useState<"password" | "email">("password");

  const onSignIn = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const result = await loginWithPassword(email.trim(), password);
      localStorage.setItem("uap_api_key", result.apiKey);
      navigate("/");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  const onEmailRecovery = async () => {
    setError(null);
    setInfo(null);
    setLoading(true);
    try {
      const out = await requestRecovery(email.trim());
      setInfo(out.message);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="layout-wide">
      <header className="page-header">
        <p className="pill-label">Account</p>
        <h1>Sign in</h1>
        <p>
          Use your email and password, or get a one-time email link. New here?{" "}
          <Link to="/">Create an account</Link>.
        </p>
      </header>

      <div className="checkout-tabs">
        <button
          type="button"
          className={`btn ${tab === "password" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("password")}
        >
          Password
        </button>
        <button
          type="button"
          className={`btn ${tab === "email" ? "btn-primary" : "btn-secondary"}`}
          onClick={() => setTab("email")}
        >
          Email link
        </button>
      </div>

      {error && <div className="error">{error}</div>}
      {info && <div className="card signup-info">{info}</div>}

      {tab === "password" && (
        <form className="card signup-card" onSubmit={(event) => void onSignIn(event)}>
          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
              autoComplete="email"
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="current-password"
              required
              minLength={8}
            />
          </label>
          <button type="submit" className="btn btn-primary" disabled={loading}>
            {loading ? "…" : "Sign in"}
          </button>
        </form>
      )}

      {tab === "email" && (
        <div className="card signup-card">
          <label>
            Email
            <input
              type="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@company.com"
            />
          </label>
          <button
            type="button"
            className="btn btn-primary"
            disabled={loading || !email.trim()}
            onClick={onEmailRecovery}
          >
            {loading ? "…" : "Email me a sign-in link"}
          </button>
        </div>
      )}
    </div>
  );
}

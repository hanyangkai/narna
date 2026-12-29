import { useEffect, useState, type FormEvent } from "react";
import Reveal from "../components/effects/Reveal";
import { Link, useNavigate } from "react-router-dom";
import { signupAccount } from "../api";
import SocialLoginButtons from "../components/SocialLoginButtons";
import { useLang } from "../i18n";
import { homeAfterSignIn, shopEntry } from "../shopAccount";
import { signupProblem } from "../lib/signupProblem";
import { SHOP_STORAGE } from "./shop/shopApi";

const SIGN_IN_PATH = "/?login=1";

/** One NARNA account for everything: chat, work, AI team and sales. Plans and payment live in Settings. */
export default function Signup() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ReturnType<typeof signupProblem> | null>(null);

  useEffect(() => {
    document.title = `NARNA — ${t("signup.title")}`;
  }, [lang, t]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (password.length < 8 || password.length > 64) {
      setProblem("password");
      return;
    }
    setBusy(true);
    setProblem(null);
    try {
      // "shop" only picks the Vietnamese sales welcome email; the account itself is the same.
      const out = await signupAccount(email.trim(), name.trim() || undefined, shopEntry() ? "shop" : undefined, password);
      localStorage.setItem("uap_api_key", out.apiKey);
      localStorage.removeItem(SHOP_STORAGE);
      navigate(homeAfterSignIn());
    } catch (e) {
      setProblem(signupProblem(e instanceof Error ? e.message : String(e)));
      setBusy(false);
    }
  };

  return (
    <div className="layout-wide signup-page signup-single">
      <Link to="/" className="signup-brand"><img src="/brand/narna-logo.png" alt="NARNA" /></Link>
      <header className="page-header">
        <h1>{t("signup.title")}</h1>
        <p>{t("signup.lead")}</p>
      </header>
      <Reveal y={16}><form className="card signup-card" onSubmit={(event) => void submit(event)}>
        <SocialLoginButtons next={homeAfterSignIn() === "/" ? "/app" : homeAfterSignIn()} labelPrefix={t("auth.continueWith")} />
        {problem && (
          <div className="error signup-error" role="alert">
            {t(`signup.error.${problem}`)}
            {problem === "exists" && <> <Link to={SIGN_IN_PATH}>{t("nav.signIn")}</Link></>}
          </div>
        )}
        <label>
          {t("signup.name")}
          <input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" maxLength={120} />
        </label>
        <label>
          {t("auth.email")}
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
        </label>
        <label>
          {t("signup.password")}
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" minLength={8} maxLength={64} required />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? t("signup.creating") : t("signup.create")}
        </button>
        <p className="signup-foot">{t("signup.plans")}</p>
        <p className="signup-foot">{t("signup.haveAccount")} <Link to={SIGN_IN_PATH}>{t("nav.signIn")}</Link></p>
        <p className="signup-foot"><Link to="/terms">{t("settings.terms")}</Link> · <Link to="/privacy">{t("settings.privacy")}</Link></p>
      </form></Reveal>
    </div>
  );
}

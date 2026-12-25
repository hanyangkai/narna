import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { signupAccount } from "../api";
import SocialLoginButtons from "../components/SocialLoginButtons";
import { useLang } from "../i18n";
import { rememberShopAccount, shopHomePath, shopLoginPath } from "../shopAccount";
import { shopSignupProblem } from "../lib/shopSignup";
import { api, SHOP_STORAGE } from "./shop/shopApi";

/** Signup for shop owners: /signup?product=shop. Plans and VietQR payment live inside the workspace. */
export default function ShopSignup() {
  const { t, lang } = useLang();
  const navigate = useNavigate();
  const [shopName, setShopName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<ReturnType<typeof shopSignupProblem> | null>(null);

  useEffect(() => {
    document.title = `NARNA — ${t("shopSignup.title")}`;
  }, [lang, t]);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (password.length < 8 || password.length > 64) {
      setProblem("password");
      return;
    }
    setBusy(true);
    setProblem(null);
    const name = shopName.trim();
    try {
      const out = await signupAccount(email.trim(), name || undefined, "shop", password);
      localStorage.setItem("uap_api_key", out.apiKey);
      localStorage.removeItem(SHOP_STORAGE);
      rememberShopAccount();
      if (name) {
        // The workspace opens a shop by itself when this fails, so the owner is never stuck here.
        await api("/shops", { method: "POST", json: { name, reuse_if_any: true } }).catch(() => undefined);
      }
      navigate(shopHomePath());
    } catch (e) {
      setProblem(shopSignupProblem(e instanceof Error ? e.message : String(e)));
      setBusy(false);
    }
  };

  return (
    <div className="layout-wide signup-page shop-signup">
      <Link to="/business" className="shop-signup-brand"><img src="/brand/narna-logo.png" alt="NARNA" /></Link>
      <header className="page-header">
        <h1>{t("shopSignup.title")}</h1>
        <p>{t("shopSignup.lead")}</p>
      </header>
      <form className="card signup-card" onSubmit={(event) => void submit(event)}>
        <SocialLoginButtons next={shopHomePath()} product="shop" labelPrefix={t("auth.continueWith")} />
        {problem && (
          <div className="error signup-error" role="alert">
            {t(`shopSignup.error.${problem}`)}
            {problem === "exists" && <> <Link to={shopLoginPath()}>{t("nav.signIn")}</Link></>}
          </div>
        )}
        <label>
          {t("shopSignup.shopName")}
          <input value={shopName} onChange={(e) => setShopName(e.target.value)} placeholder={t("shopSignup.shopNameExample")} autoComplete="organization" maxLength={120} />
        </label>
        <label>
          {t("auth.email")}
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" required />
        </label>
        <label>
          {t("shopSignup.password")}
          <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="new-password" minLength={8} maxLength={64} required />
        </label>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {busy ? t("shopSignup.creating") : t("shopSignup.create")}
        </button>
        <p className="signup-foot">{t("shopSignup.plans")}</p>
        <p className="signup-foot">{t("shopSignup.haveAccount")} <Link to={shopLoginPath()}>{t("nav.signIn")}</Link></p>
        <p className="signup-foot"><Link to="/terms">{t("settings.terms")}</Link> · <Link to="/privacy">{t("settings.privacy")}</Link></p>
      </form>
    </div>
  );
}

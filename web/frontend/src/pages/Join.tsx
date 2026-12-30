import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { acceptInvite, lookAtInvite, type Invite } from "../api";
import { roleName } from "../components/AccessPeople";
import { useLang } from "../i18n";
import { dropInvite, keepInvite, keptInvite } from "../shopAccount";

/** The page behind an invite link. The token is after the #, so it does not reach a server log. */
export default function Join() {
  const { t } = useLang();
  const navigate = useNavigate();
  const [token] = useState(() => window.location.hash.slice(1) || keptInvite());
  const [invite, setInvite] = useState<Invite | null>(null);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const key = localStorage.getItem("uap_api_key") || "";
  useEffect(() => {
    // Kept only until the person has signed in.
    if (token) keepInvite(token);
    lookAtInvite(token).then(setInvite).catch(() => { dropInvite(); setFailed(true); });
  }, [token]);

  const accept = async () => {
    setBusy(true);
    try {
      const path = await acceptInvite(token, key);
      dropInvite();
      navigate(path);
    } catch {
      setFailed(true);
      dropInvite();
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="layout-wide signup-page signup-single">
      <div className="share-app join-card">
        <h1>{t("join.title")}</h1>
        {failed ? <p role="alert">{t("join.gone")}</p> : !invite ? <p aria-live="polite">{t("share.rows.loading")}</p> : (
          <>
            <p>{t("join.lead").replace("{from}", invite.from || "NARNA").replace("{title}", invite.title)}</p>
            <p>{t("access.role")}: <strong>{t(roleName(invite.role, invite.kind))}</strong></p>
            <div className="share-app-actions">
              {key ? <button type="button" className="is-main" disabled={busy} onClick={() => void accept()}>{t("join.accept")}</button> : <Link className="is-main" to="/signup">{t("join.signIn")}</Link>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

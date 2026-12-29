import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  getCompanyCustomization,
  patchCompanyDraft,
  publishCompanyCustomization,
  saveCompanyTemplate,
  type CompanyCustomization,
} from "../../api";
import { useT } from "../../i18n";

export function CompanyCustomize({ apiKey, companyId }: { apiKey: string; companyId: string }) {
  const t = useT();
  const [row, setRow] = useState<CompanyCustomization | null>(null);
  const [voice, setVoice] = useState("");
  const [blocked, setBlocked] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = () => {
    getCompanyCustomization(companyId, apiKey)
      .then((next) => {
        setRow(next);
        const brand = next.draft?.brand || next.published.brand;
        const rules = next.draft?.rules || next.published.rules;
        setVoice(String(brand?.voice || ""));
        setBlocked((rules?.blockedTools || []).join(", "));
      })
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("companyCustomize.loadError")));
  };

  useEffect(() => {
    load();
  }, [apiKey, companyId]);

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!row) return;
    try {
      const saved = await patchCompanyDraft(companyId, apiKey, {
        baseVersion: row.baseVersion,
        brand: { voice },
        rules: { blockedTools: blocked.split(",").map((item) => item.trim()).filter(Boolean) },
      });
      setRow(saved);
      setNotice(t("companyCustomize.saved"));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("companyCustomize.saveError"));
      load();
    }
  };

  return (
    <div className="app-panel app-customize">
      <div className="app-panel-inner">
        <p><Link to={`/companies/${companyId}`}>{t("companyCustomize.back")}</Link></p>
        <h2>{t("companyCustomize.title")}</h2>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        <form className="app-form" onSubmit={(event) => void save(event)}>
          <label>{t("companyCustomize.voice")}<input value={voice} onChange={(event) => setVoice(event.target.value)} /></label>
          <label>{t("companyCustomize.blocked")}<input value={blocked} onChange={(event) => setBlocked(event.target.value)} /></label>
          <button type="submit" className="app-card-action">{t("companyCustomize.saveDraft")}</button>
        </form>
        <button type="button" className="app-card-action" onClick={() => {
          void publishCompanyCustomization(companyId, apiKey).then((next) => { setRow(next); setNotice(t("companyCustomize.published")); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("companyCustomize.saveError")));
        }}>{t("companyCustomize.publish")}</button>
        <button type="button" className="app-card-action" onClick={() => {
          void saveCompanyTemplate(companyId, apiKey).then(() => setNotice(t("companyCustomize.templateSaved"))).catch((err: unknown) => setError(err instanceof Error ? err.message : t("companyCustomize.saveError")));
        }}>{t("companyCustomize.saveTemplate")}</button>
        <h3>{t("company.approvalNotes")}</h3>
        <p className="app-muted">{t("company.approvalNotesHelp")}</p>
        <ul>
          {(row?.approvalPolicyNotes || []).map((note) => <li key={note}>{note}</li>)}
        </ul>
        <p><Link to={`/companies/${companyId}/organization`}>{t("companyCustomize.organization")}</Link></p>
      </div>
    </div>
  );
}

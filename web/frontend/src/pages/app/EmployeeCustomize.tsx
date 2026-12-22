import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  archiveEmployee,
  duplicateEmployee,
  exportEmployee,
  getEmployee,
  patchEmployeeDraft,
  previewEmployee,
  publishEmployee,
  resetEmployee,
  restoreEmployeeVersion,
  suggestEmployeeDraft,
  listEmployeeVersions,
  unarchiveEmployee,
  type EmployeeDetail,
} from "../../api";
import { useT } from "../../i18n";

type Props = { apiKey: string; employeeKey: string };

export function EmployeeCustomize({ apiKey, employeeKey }: Props) {
  const t = useT();
  const [detail, setDetail] = useState<EmployeeDetail | null>(null);
  const [advanced, setAdvanced] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [tone, setTone] = useState("");
  const [approval, setApproval] = useState("ask-important");
  const [instructions, setInstructions] = useState("");
  const [schedule, setSchedule] = useState("");
  const [previewText, setPreviewText] = useState("");
  const [preview, setPreview] = useState<{ published: string; draft: string } | null>(null);
  const [spoken, setSpoken] = useState("");
  const [versions, setVersions] = useState<Array<{ version: number; name?: string }>>([]);

  const load = () => {
    getEmployee(employeeKey, apiKey)
      .then((row) => {
        setDetail(row);
        const view = row.draftView || row.employee;
        setName(String(view.profile?.name || ""));
        setTone(String(view.profile?.tone || ""));
        setInstructions(String(view.profile?.instructions || ""));
        setSchedule(String((view as { work?: { schedule?: string } }).work?.schedule || ""));
        setApproval(Number(view.rules?.requireApprovalFrom || 3) <= 1 ? "always" : "ask-important");
        return listEmployeeVersions(row.employee.employeeId, apiKey);
      })
      .then(setVersions)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.loadError")));
  };

  useEffect(() => {
    load();
  }, [apiKey, employeeKey]);

  const employeeId = detail?.employee.employeeId || employeeKey;

  const save = async (event: FormEvent) => {
    event.preventDefault();
    if (!detail) return;
    setError(null);
    try {
      const saved = await patchEmployeeDraft(employeeId, apiKey, {
        baseVersion: detail.baseVersion,
        profile: { name, tone, instructions },
        work: { schedule },
        rules: { requireApprovalFrom: approval === "always" ? 1 : 3 },
      });
      setDetail(saved);
      setNotice(t("customize.saved"));
    } catch (err) {
      setError(err instanceof Error ? err.message : t("customize.saveError"));
      load();
    }
  };

  return (
    <div className="app-panel app-customize">
      <div className="app-panel-inner">
        <p><Link to={`/agents/${employeeKey}`}>{t("customize.back")}</Link></p>
        <h2>{t("customize.title")}</h2>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        <form className="app-form" onSubmit={(event) => void save(event)}>
          <label>{t("customize.name")}<input value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label>{t("customize.tone")}<input value={tone} onChange={(event) => setTone(event.target.value)} /></label>
          <label>{t("customize.schedule")}<input value={schedule} onChange={(event) => setSchedule(event.target.value)} /></label>
          <fieldset>
            <legend>{t("customize.permission")}</legend>
            <label><input type="radio" name="approval" checked={approval === "always"} onChange={() => setApproval("always")} /> {t("customize.alwaysAsk")}</label>
            <label><input type="radio" name="approval" checked={approval === "ask-important"} onChange={() => setApproval("ask-important")} /> {t("customize.askImportant")}</label>
          </fieldset>
          <button type="button" className="app-card-action" onClick={() => setAdvanced((value) => !value)}>
            {advanced ? t("customize.hideAdvanced") : t("customize.showAdvanced")}
          </button>
          {advanced && (
            <label>{t("customize.instructions")}<textarea value={instructions} onChange={(event) => setInstructions(event.target.value)} rows={5} /></label>
          )}
          <button type="submit" className="app-card-action">{t("customize.saveDraft")}</button>
        </form>
        <div className="app-customize-actions">
          <button type="button" className="app-card-action" onClick={() => {
            void publishEmployee(employeeId, apiKey).then((row) => { setDetail(row); setNotice(t("customize.published")); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.publish")}</button>
          <button type="button" className="app-card-action" onClick={() => {
            void resetEmployee(employeeId, apiKey, "all").then((row) => { setDetail(row); load(); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.reset")}</button>
          <button type="button" className="app-card-action" onClick={() => {
            void duplicateEmployee(employeeId, apiKey).then(() => setNotice(t("customize.duplicated"))).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.duplicate")}</button>
          <button type="button" className="app-card-action" onClick={() => {
            void exportEmployee(employeeId, apiKey).then((payload) => {
              void navigator.clipboard.writeText(JSON.stringify(payload, null, 2));
              setNotice(t("customize.exported"));
            }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.export")}</button>
          <button type="button" className="app-card-action" onClick={() => {
            void archiveEmployee(employeeId, apiKey).then(() => setNotice(t("customize.archived"))).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.archive")}</button>
          <button type="button" className="app-card-action" onClick={() => {
            void unarchiveEmployee(employeeId, apiKey).then((row) => { setDetail(row); setNotice(t("customize.restored")); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
          }}>{t("customize.unarchive")}</button>
        </div>
        <form className="app-form" onSubmit={(event) => {
          event.preventDefault();
          void previewEmployee(employeeId, apiKey, previewText).then((row) => {
            setPreview({ published: row.published.answer, draft: row.draft.answer });
          }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
        }}>
          <label>{t("customize.previewPrompt")}<textarea value={previewText} onChange={(event) => setPreviewText(event.target.value)} rows={3} required /></label>
          <button type="submit" className="app-card-action">{t("customize.preview")}</button>
        </form>
        {preview && (
          <div className="app-customize-preview">
            <section><h3>{t("customize.publishedAnswer")}</h3><p>{preview.published}</p></section>
            <section><h3>{t("customize.draftAnswer")}</h3><p>{preview.draft}</p></section>
          </div>
        )}
        <form className="app-form" onSubmit={(event) => {
          event.preventDefault();
          void suggestEmployeeDraft(employeeId, apiKey, spoken).then((suggestion) => {
            if (suggestion.permissionIncreased && !window.confirm(t("customize.confirmPermission"))) return;
            if (!detail) return;
            return patchEmployeeDraft(employeeId, apiKey, { baseVersion: detail.baseVersion, ...suggestion.patch }).then((row) => {
              setDetail(row);
              load();
            });
          }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
        }}>
          <label>{t("customize.suggest")}<input value={spoken} onChange={(event) => setSpoken(event.target.value)} /></label>
          <button type="submit" className="app-card-action">{t("customize.applySuggestion")}</button>
        </form>
        <h3>{t("customize.history")}</h3>
        <ul>
          {versions.map((row) => (
            <li key={row.version}>
              <button type="button" className="app-card-action" onClick={() => {
                void restoreEmployeeVersion(employeeId, apiKey, row.version).then((next) => { setDetail(next); load(); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("customize.saveError")));
              }}>{t("customize.restore")} {row.version}</button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

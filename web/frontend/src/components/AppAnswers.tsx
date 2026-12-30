import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getAppAi, listAppTemplates, setAppAi, startAppTemplate, type AppAi, type AppTemplate, type SharedApp } from "../api";
import { useLang } from "../i18n";

/** The owner lets NARNA answer the visitors, and writes what it may say. `whenAsked` hides it for a page without a question box. */
export function AppAnswers({ app, apiKey, whenAsked }: { app: SharedApp; apiKey: string; whenAsked?: boolean }) {
  const { t } = useLang();
  const [ai, setAi] = useState<AppAi | null>(null);
  const [facts, setFacts] = useState("");
  const [perDay, setPerDay] = useState(50);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<"share.links.failed" | "ai.saved" | null>(null);
  useEffect(() => {
    getAppAi(app.id, apiKey).then((next) => { setAi(next); setFacts(next.facts); setPerDay(next.perDay); }).catch(() => setNote("share.links.failed"));
  }, [app.id, apiKey]);
  if (!ai) return note ? <p role="alert">{t(note)}</p> : null;
  if (whenAsked && !ai.asks) return null;
  const save = async (on: boolean) => {
    setBusy(true);
    setNote(null);
    try {
      setAi(await setAppAi(app.id, { on, facts, perDay }, apiKey));
      setNote("ai.saved");
    } catch {
      setNote("share.links.failed");
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="share-app-rows" onSubmit={(event) => { event.preventDefault(); void save(true); }}>
      <strong>{t("ai.title")}</strong>
      <p>{t(ai.asks ? "ai.lead" : "ai.missing")}</p>
      <label>{t("ai.facts")}<textarea rows={5} maxLength={6000} required value={facts} placeholder={t("ai.factsHint")} onChange={(event) => setFacts(event.target.value)} /></label>
      <label>{t("ai.perDay")}<input type="number" min={1} max={500} required value={perDay} onChange={(event) => setPerDay(Number(event.target.value))} /></label>
      {ai.on && <p>{t("ai.used").replace("{n}", String(ai.usedToday)).replace("{total}", String(ai.perDay))}</p>}
      <div className="share-app-actions">
        <button type="submit" className="is-main" disabled={busy}>{t(ai.on ? "ai.save" : "ai.on")}</button>
        {ai.on && <button type="button" disabled={busy} onClick={() => void save(false)}>{t("ai.off")}</button>}
      </div>
      {note && <p role={note === "ai.saved" ? "status" : "alert"}>{t(note)}</p>}
    </form>
  );
}

/** Finished apps for a business. One tap opens a chat that holds the app. */
export function AppTemplates({ apiKey }: { apiKey: string }) {
  const { t } = useLang();
  const navigate = useNavigate();
  const [rows, setRows] = useState<AppTemplate[]>([]);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => { listAppTemplates().then(setRows).catch(() => setRows([])); }, []);
  if (!rows.length) return null;
  const start = async (row: AppTemplate) => {
    setBusy(true);
    setFailed(false);
    try {
      navigate(`/chat/${await startAppTemplate(row.id, apiKey)}`, { state: { draft: row.ask } });
    } catch {
      setFailed(true);
      setBusy(false);
    }
  };
  return (
    <div className="share-app">
      <strong>{t("templates.title")}</strong>
      <p>{t("templates.lead")}</p>
      <ul className="app-templates">
        {rows.map((row) => <li key={row.id}><button type="button" className="ask-artifact-card" disabled={busy} onClick={() => void start(row)}><strong>{row.title}</strong><span>{row.about}</span></button></li>)}
      </ul>
      {failed && <p role="alert">{t("share.links.failed")}</p>}
    </div>
  );
}

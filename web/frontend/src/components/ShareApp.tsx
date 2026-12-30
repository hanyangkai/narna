import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { listSharedApps, shareApp, switchSharedApp, type MadeFile, type SharedApp } from "../api";
import { useLang } from "../i18n";
import type { TranslationKey } from "../i18n/en";

export function shareErrorKey(error: unknown): TranslationKey {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("password field")) return "share.error.password";
  if (raw.includes("too large")) return "share.error.large";
  if (raw.includes("apps for one account")) return "share.error.limit";
  if (raw.includes("paused for a check")) return "share.error.paused";
  return "share.error.other";
}

function AppLink({ app, apiKey, onChange }: { app: SharedApp; apiKey: string; onChange: (app: SharedApp) => void }) {
  const { t } = useLang();
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(app.url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setError("share.error.copy");
    }
  };
  const flip = async () => {
    setBusy(true);
    setError(null);
    try {
      onChange(await switchSharedApp(app.id, app.status !== "on", apiKey));
    } catch (err) {
      setError(shareErrorKey(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="share-app">
      <p><strong>{app.title}</strong> <span>{app.status === "on" ? t("share.opens").replace("{n}", String(app.opens)) : t(app.status === "off" ? "share.off" : "share.paused")}</span></p>
      {app.status === "on" && <input readOnly value={app.url} aria-label={t("share.link")} onFocus={(event) => event.target.select()} />}
      <div className="share-app-actions">
        {app.status === "on" && <button type="button" className="is-main" onClick={() => void copy()}>{copied ? t("share.copied") : t("share.copy")}</button>}
        {app.status === "on" && <a href={app.url} target="_blank" rel="noreferrer">{t("share.open")}</a>}
        {app.status !== "blocked" && <button type="button" disabled={busy} onClick={() => void flip()}>{t(app.status === "on" ? "share.turnOff" : "share.turnOn")}</button>}
      </div>
      {error && <p role="alert">{t(error)}</p>}
    </div>
  );
}

/** Makes a link for a web page that an answer made, or sends the new version to a link that people already have. */
export function ShareApp({ file, apiKey }: { file: MadeFile; apiKey?: string }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const [apps, setApps] = useState<SharedApp[] | null>(null);
  const [title, setTitle] = useState(file.title);
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const show = async () => {
    setOpen(true);
    if (!apiKey) return;
    setError(null);
    try {
      setApps(await listSharedApps(apiKey));
    } catch {
      setError("share.error.load");
    }
  };
  if (!open) return <button type="button" className="ask-artifact-card" onClick={() => void show()}><strong>{t("share.title")}</strong><span>{t("share.lead")}</span></button>;
  if (!apiKey) return <div className="share-app"><p>{t("share.signIn")}</p><div className="share-app-actions"><Link to="/signup">{t("share.signInAction")}</Link></div></div>;

  const replace = (next: SharedApp) => setApps((rows) => [next, ...(rows || []).filter((row) => row.id !== next.id)]);
  const shared = apps?.find((row) => row.artifactId === file.artifactId);
  if (shared) return <AppLink app={shared} apiKey={apiKey} onChange={replace} />;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      replace(await shareApp({ artifactId: file.artifactId, title, appId: target || undefined }, apiKey));
    } catch (err) {
      setError(shareErrorKey(err));
    } finally {
      setBusy(false);
    }
  };
  const usable = (apps || []).filter((row) => row.status !== "blocked");
  return (
    <form className="share-app" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <label>{t("share.name")}<input required maxLength={80} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      {usable.length > 0 && (
        <label>{t("share.where")}
          <select value={target} onChange={(event) => setTarget(event.target.value)}>
            <option value="">{t("share.newLink")}</option>
            {usable.map((row) => <option key={row.id} value={row.id}>{t("share.update").replace("{name}", row.title)}</option>)}
          </select>
        </label>
      )}
      <p>{t("share.public")}</p>
      <div className="share-app-actions">
        <button type="submit" className="is-main" disabled={busy || apps === null || !title.trim()}>{busy ? t("share.busy") : t(target ? "share.updateAction" : "share.create")}</button>
        <button type="button" onClick={() => setOpen(false)}>{t("share.close")}</button>
      </div>
      {error && <p role="alert">{t(error)}</p>}
    </form>
  );
}

/** Every link of the account, so that one can be copied again or turned off later. */
export function SharedApps({ apiKey }: { apiKey: string }) {
  const { t } = useLang();
  const [apps, setApps] = useState<SharedApp[]>([]);
  const load = useCallback(() => { listSharedApps(apiKey).then(setApps).catch(() => setApps([])); }, [apiKey]);
  useEffect(load, [load]);
  if (!apps.length) return null;
  return (
    <section>
      <h3>{t("share.mine")}</h3>
      {apps.map((app) => <AppLink key={app.id} app={app} apiKey={apiKey} onChange={(next) => setApps((rows) => rows.map((row) => (row.id === next.id ? next : row)))} />)}
    </section>
  );
}

import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { appPhoto, appRowsCsv, getAppLinks, listAppRows, listAppVersions, listSharedApps, removeAppRow, restoreApp, retryAppLinks, setAppInvitedOnly, setAppLinks, shareApp, switchSharedApp, type MadeFile, type SharedApp, type SharedAppLinks, type SharedAppRow, type SharedAppVersion } from "../api";
import { useLang } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { AccessPeople, roleName } from "./AccessPeople";
import { AppAnswers, AppTemplates } from "./AppAnswers";
import { AppEditor } from "./AppEditor";

export function shareErrorKey(error: unknown): TranslationKey {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("password field")) return "share.error.password";
  if (raw.includes("too large")) return "share.error.large";
  if (raw.includes("apps for one account")) return "share.error.limit";
  if (raw.includes("paused for a check")) return "share.error.paused";
  return "share.error.other";
}

const cell = (value: unknown) => (typeof value === "string" ? value : value == null ? "" : JSON.stringify(value));

function RowPhoto({ app, name, value, apiKey }: { app: SharedApp; name: string; value: string; apiKey: string }) {
  const { t } = useLang();
  const [url, setUrl] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made = "";
    let gone = false;
    appPhoto(app.id, value, apiKey).then((blob) => { if (!gone) { made = URL.createObjectURL(blob); setUrl(made); } }).catch(() => { if (!gone) setFailed(true); });
    return () => { gone = true; if (made) URL.revokeObjectURL(made); };
  }, [app.id, value, apiKey]);
  if (failed) return <>{t("share.rows.noPhoto")}</>;
  return url ? <a href={url} target="_blank" rel="noreferrer"><img src={url} alt={name} /></a> : <>{t("share.rows.loading")}</>;
}

/** Earlier versions of the page behind the link. The link stays the same. */
export function AppVersions({ app, apiKey, onChange }: { app: SharedApp; apiKey: string; onChange: (app: SharedApp) => void }) {
  const { t } = useLang();
  const [versions, setVersions] = useState<SharedAppVersion[] | null>(null);
  const [error, setError] = useState<TranslationKey | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { listAppVersions(app.id, apiKey).then(setVersions).catch(() => setError("share.versions.failed")); }, [app.id, app.updatedAt, apiKey]);
  const back = async (version: SharedAppVersion) => {
    if (!window.confirm(t("share.versions.confirm"))) return;
    setBusy(true);
    setError(null);
    try {
      onChange(await restoreApp(app.id, version.id, apiKey));
    } catch (err) {
      setError(shareErrorKey(err));
    } finally {
      setBusy(false);
    }
  };
  if (error) return <p role="alert">{t(error)}</p>;
  if (!versions) return <p aria-live="polite">{t("share.rows.loading")}</p>;
  if (!versions.length) return <p>{t("share.versions.empty")}</p>;
  return (
    <div className="share-app-rows">
      <ul>
        {versions.map((version) => (
          <li key={version.id}>
            <strong>{version.title}</strong> <small>{new Date(version.at).toLocaleString()}</small>{" "}
            <button type="button" disabled={busy} onClick={() => void back(version)}>{t("share.versions.back")}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Where the rows go as well: orders in the shop, a Google Sheet. */
export function AppLinks({ app, apiKey }: { app: SharedApp; apiKey: string }) {
  const { t } = useLang();
  const [links, setLinks] = useState<SharedAppLinks | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);
  useEffect(() => { getAppLinks(app.id, apiKey).then(setLinks).catch(() => setError("share.links.failed")); }, [app.id, apiKey]);
  const filling = Boolean(links?.waiting && !links.sheetError);
  useEffect(() => {
    if (!filling) return;
    const timer = window.setInterval(() => { getAppLinks(app.id, apiKey).then(setLinks).catch(() => undefined); }, 4000);
    return () => window.clearInterval(timer);
  }, [filling, app.id, apiKey]);
  const run = async (work: () => Promise<SharedAppLinks>) => {
    setBusy(true);
    setError(null);
    try {
      setLinks(await work());
    } catch (err) {
      const raw = err instanceof Error ? err.message : "";
      setError(raw.includes("not_connected") ? "share.links.connect" : raw.includes("insufficient_scope") ? "share.links.reconnect" : "share.links.failed");
    } finally {
      setBusy(false);
    }
  };
  if (!links) return error ? <p role="alert">{t(error)}</p> : <p aria-live="polite">{t("share.rows.loading")}</p>;
  const usable = links.sheets === "ready";
  return (
    <div className="share-app-rows">
      {links.shops.length > 0 ? (
        <label>{t("share.links.shop")}
          <select disabled={busy} value={links.shopId ?? ""} onChange={(event) => { const shopId = event.target.value ? Number(event.target.value) : null; void run(() => setAppLinks(app.id, { shopId }, apiKey)); }}>
            <option value="">{t("share.links.noShop")}</option>
            {links.shops.map((shop) => <option key={shop.id} value={shop.id}>{shop.name}</option>)}
          </select>
        </label>
      ) : <p>{t("share.links.makeShop")} <Link to="/social-business">{t("share.links.openShop")}</Link></p>}
      {links.shopId && <p>{t("share.links.shopHint")}</p>}
      <strong>Google Sheets</strong>
      {links.sheetUrl ? (
        <>
          {links.sheetError && <p role="alert">{t(links.sheetError === "not_connected" ? "share.links.connect" : links.sheetError === "insufficient_scope" ? "share.links.reconnect" : "share.links.stuck")} {links.sheetError !== "failed" && <Link to="/connections">{t("share.links.openConnections")}</Link>}</p>}
          {links.waiting > 0 && <p>{t("share.links.waiting").replace("{n}", String(links.waiting))}</p>}
          <div className="share-app-actions">
            <a href={links.sheetUrl} target="_blank" rel="noreferrer">{t("share.links.openSheet")}</a>
            {links.waiting > 0 && <button type="button" disabled={busy} onClick={() => void run(() => retryAppLinks(app.id, apiKey))}>{t("share.links.retry")}</button>}
            <button type="button" disabled={busy} onClick={() => void run(() => setAppLinks(app.id, { sheet: false }, apiKey))}>{t("share.links.sheetOff")}</button>
          </div>
        </>
      ) : usable ? (
        <>
          <p>{t("share.links.sheetHint")}</p>
          <div className="share-app-actions"><button type="button" className="is-main" disabled={busy} onClick={() => void run(() => setAppLinks(app.id, { sheet: true }, apiKey))}>{t("share.links.sheetOn")}</button></div>
        </>
      ) : <p>{t(links.sheets === "connect" ? "share.links.connect" : "share.links.reconnect")} <Link to="/connections">{t("share.links.openConnections")}</Link></p>}
      {error && <p role="alert">{t(error)}</p>}
    </div>
  );
}

/** What visitors sent through the app: orders, bookings, votes. */
export function AppRows({ app, apiKey }: { app: SharedApp; apiKey: string }) {
  const { t } = useLang();
  const [rows, setRows] = useState<SharedAppRow[] | null>(null);
  const [total, setTotal] = useState(0);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => {
    listAppRows(app.id, apiKey).then((data) => { setRows(data.rows); setTotal(data.total); setFailed(false); }).catch(() => setFailed(true));
  }, [app.id, apiKey]);
  useEffect(load, [load]);

  if (failed) return <p role="alert">{t("share.rows.failed")} <button type="button" onClick={load}>{t("share.rows.retry")}</button></p>;
  if (!rows) return <p aria-live="polite">{t("share.rows.loading")}</p>;
  if (!rows.length) return <p>{t("share.rows.empty")}</p>;
  const save = async () => {
    try {
      const url = URL.createObjectURL(await appRowsCsv(app.id, apiKey));
      const link = document.createElement("a");
      link.href = url;
      link.download = `${app.title}.csv`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      setFailed(true);
    }
  };
  const drop = (row: SharedAppRow) => {
    if (!window.confirm(t("share.rows.confirm"))) return;
    removeAppRow(app.id, row.id, apiKey).then(load).catch(() => setFailed(true));
  };
  return (
    <div className="share-app-rows">
      <ul>
        {rows.map((row) => (
          <li key={row.id}>
            <small>{new Date(row.at).toLocaleString()} · {row.list}{row.cancelled && <strong> · {t("share.rows.cancelled")}</strong>}</small>
            <dl>{Object.entries(row.data).map(([key, value]) => <div key={key}><dt>{key}</dt><dd>{typeof value === "string" && /^photo:[\w-]{16,32}$/.test(value) ? <RowPhoto app={app} name={key} value={value} apiKey={apiKey} /> : cell(value)}</dd></div>)}</dl>
            {(app.role === "owner" || app.role === "edit") && <button type="button" onClick={() => drop(row)}>{t("share.rows.remove")}</button>}
          </li>
        ))}
      </ul>
      {total > rows.length && <p>{t("share.rows.more").replace("{n}", String(rows.length)).replace("{total}", String(total))}</p>}
      <div className="share-app-actions"><button type="button" onClick={() => void save()}>{t("share.rows.csv")}</button></div>
    </div>
  );
}

function AppLink({ app, apiKey, onChange }: { app: SharedApp; apiKey: string; onChange: (app: SharedApp) => void }) {
  const { t } = useLang();
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [shown, setShown] = useState<"rows" | "links" | "versions" | "people" | "editor" | null>(null);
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
  const mine = app.role === "owner";
  const canEdit = mine || app.role === "edit";
  const change = async (work: () => Promise<SharedApp>) => {
    setBusy(true);
    setError(null);
    try {
      onChange(await work());
    } catch (err) {
      setError(shareErrorKey(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="share-app">
      <p><strong>{app.title}</strong> <span>{!mine && `${t("access.shared")} (${t(roleName(app.role))}) · `}{app.status === "on" ? t("share.opens").replace("{n}", String(app.opens)) : t(app.status === "off" ? "share.off" : "share.paused")}</span></p>
      {app.status === "on" && <input readOnly value={app.url} aria-label={t("share.link")} onFocus={(event) => event.target.select()} />}
      <div className="share-app-actions">
        {app.status === "on" && <button type="button" className="is-main" onClick={() => void copy()}>{copied ? t("share.copied") : t("share.copy")}</button>}
        {app.status === "on" && <a href={app.url} target="_blank" rel="noreferrer">{t("share.open")}</a>}
        {mine && app.status !== "blocked" && <button type="button" disabled={busy} onClick={() => void change(() => switchSharedApp(app.id, app.status !== "on", apiKey))}>{t(app.status === "on" ? "share.turnOff" : "share.turnOn")}</button>}
        <button type="button" aria-expanded={shown === "rows"} onClick={() => setShown(shown === "rows" ? null : "rows")}>{t("share.rows.title")}</button>
        <button type="button" aria-expanded={shown === "editor"} onClick={() => setShown(shown === "editor" ? null : "editor")}>{t("editor.title")}</button>
        {mine && <button type="button" aria-expanded={shown === "people"} onClick={() => setShown(shown === "people" ? null : "people")}>{t("access.title")}</button>}
        {mine && <button type="button" aria-expanded={shown === "links"} onClick={() => setShown(shown === "links" ? null : "links")}>{t("share.links.title")}</button>}
        {canEdit && app.status !== "blocked" && <button type="button" aria-expanded={shown === "versions"} onClick={() => setShown(shown === "versions" ? null : "versions")}>{t("share.versions.title")}</button>}
      </div>
      {shown === "rows" && <AppRows app={app} apiKey={apiKey} />}
      {shown === "editor" && <AppEditor app={app} apiKey={apiKey} />}
      {shown === "people" && (
        <>
          <label className="app-editor-pick"><input type="checkbox" checked={app.invitedOnly} disabled={busy || app.status === "blocked"} onChange={(event) => { const only = event.target.checked; void change(() => setAppInvitedOnly(app.id, only, apiKey)); }} /> {t("access.only")}</label>
          <AccessPeople kind="app" id={app.id} apiKey={apiKey} />
        </>
      )}
      {shown === "links" && <><AppLinks app={app} apiKey={apiKey} /><AppAnswers app={app} apiKey={apiKey} /></>}
      {shown === "versions" && <AppVersions app={app} apiKey={apiKey} onChange={onChange} />}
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
  const usable = (apps || []).filter((row) => row.status !== "blocked" && (row.role === "owner" || (row.role === "edit" && row.status === "on")));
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
  return (
    <section>
      <h3>{t("share.mine")}</h3>
      <AppTemplates apiKey={apiKey} />
      {apps.map((app) => <AppLink key={app.id} app={app} apiKey={apiKey} onChange={(next) => setApps((rows) => rows.map((row) => (row.id === next.id ? next : row)))} />)}
    </section>
  );
}

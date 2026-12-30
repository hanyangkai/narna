import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { addNote, changeAppInChat, finishNote, getAppPass, listNotes, removeNote, type SharedApp, type SharedNote } from "../api";
import { useLang } from "../i18n";
import type { TranslationKey } from "../i18n/en";

type Spot = { tag: string; text: string; code: string };

/** The message for the chat: what to change, and the exact piece of the page that the person pointed at. */
export function changeRequest(note: string, spot: Spot | null, at: string): string {
  return spot ? `${note.trim()}\n\n${at}: ${spot.text || spot.tag}\n\`${spot.code.replace(/`/g, "'")}\`` : note.trim();
}

/** Point at a part of the app, then ask NARNA to change it or leave a comment for the others. */
export function AppEditor({ app, apiKey }: { app: SharedApp; apiKey: string }) {
  const { t } = useLang();
  const navigate = useNavigate();
  const frame = useRef<HTMLIFrameElement>(null);
  const [ready, setReady] = useState(!app.invitedOnly);
  const [picking, setPicking] = useState(true);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [text, setText] = useState("");
  const [notes, setNotes] = useState<SharedNote[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);
  const load = useCallback(() => { listNotes("app", app.id, apiKey).then(setNotes).catch(() => setError("access.failed")); }, [app.id, apiKey]);
  useEffect(load, [load]);
  useEffect(() => {
    if (app.invitedOnly) getAppPass(app.id, apiKey).then(() => setReady(true)).catch(() => setError("access.failed"));
  }, [app.id, app.invitedOnly, apiKey]);

  const tell = useCallback((on: boolean) => frame.current?.contentWindow?.postMessage({ "narna-app": 1, type: "pick", on }, "*"), []);
  useEffect(() => tell(picking), [picking, tell]);
  useEffect(() => {
    // The app is a stranger's code: its words are only shown as text and put in the message that the person sends.
    const heard = (event: MessageEvent) => {
      const data = event.data as Record<string, unknown> | null;
      if (!frame.current || event.source !== frame.current.contentWindow || data?.["narna-app"] !== 1 || data.type !== "picked") return;
      const words = (value: unknown, limit: number) => String(value ?? "").replace(/\s+/g, " ").trim().slice(0, limit);
      setSpot({ tag: words(data.tag, 20), text: words(data.text, 120), code: words(data.code, 300) });
    };
    window.addEventListener("message", heard);
    return () => window.removeEventListener("message", heard);
  }, []);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error && err.message.includes("too large") ? "editor.large" : "access.failed");
    } finally {
      setBusy(false);
    }
  };
  const ask = (note: string, at: Spot | null) => run(async () => {
    const draft = changeRequest(note, at, t("editor.at"));
    navigate(`/chat/${await changeAppInChat(app.id, apiKey)}`, { state: { draft } });
  });
  const comment = () => run(async () => {
    await addNote("app", app.id, { text, spot: spot ? spot.text || spot.tag : "" }, apiKey);
    setText("");
    setSpot(null);
    load();
  });
  const canEdit = app.role === "owner" || app.role === "edit";
  const canComment = app.role !== "view" && !busy && Boolean(text.trim());
  return (
    <div className="share-app-rows">
      <p>{t("editor.lead")}</p>
      <label className="app-editor-pick"><input type="checkbox" checked={picking} onChange={(event) => setPicking(event.target.checked)} /> {t("editor.pick")}</label>
      {ready && app.status === "on" && <iframe ref={frame} className="app-editor-frame" title={app.title} src={`/a/${app.id}/content`} sandbox="allow-scripts allow-forms" referrerPolicy="no-referrer" onLoad={() => tell(picking)} />}
      {app.status !== "on" && <p>{t("editor.off")}</p>}
      {spot && <p role="status">{t("editor.at")}: <strong>{spot.text || spot.tag}</strong> <button type="button" className="share-app-plain" onClick={() => setSpot(null)}>{t("editor.whole")}</button></p>}
      <label>{t("editor.what")}<textarea rows={3} maxLength={2000} value={text} placeholder={t("editor.hint")} onChange={(event) => setText(event.target.value)} /></label>
      <div className="share-app-actions">
        {canEdit && <button type="button" className="is-main" disabled={!canComment} onClick={() => void ask(text, spot)}>{t("editor.ask")}</button>}
        <button type="button" disabled={!canComment} onClick={() => void comment()}>{t("editor.comment")}</button>
      </div>
      {error && <p role="alert">{t(error)}</p>}
      {notes.length > 0 && (
        <ul>
          {notes.map((note) => (
            <li key={note.id}>
              <small>{note.author} · {new Date(note.at).toLocaleString()}{note.done && ` · ${t("editor.done")}`}</small>
              {note.spot && <p>{t("editor.at")}: {note.spot}</p>}
              <p>{note.text}</p>
              <button type="button" onClick={() => void run(async () => { await finishNote("app", app.id, note.id, !note.done, apiKey); load(); })}>{t(note.done ? "editor.reopen" : "editor.finish")}</button>{" "}
              {canEdit && !note.done && <button type="button" onClick={() => void ask(note.text, note.spot ? { tag: note.spot, text: note.spot, code: note.spot } : null)}>{t("editor.ask")}</button>}{" "}
              {(note.mine || app.role === "owner") && <button type="button" onClick={() => void run(async () => { await removeNote("app", app.id, note.id, apiKey); load(); })}>{t("share.rows.remove")}</button>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

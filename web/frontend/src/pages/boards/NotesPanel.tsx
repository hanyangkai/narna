import { useCallback, useEffect, useState } from "react";
import { addNote, finishNote, listNotes, removeNote, type SharedNote } from "../../api";
import { getKey } from "../shop/shopApi";
import { when } from "./Dashboard";
import { Icon } from "./Icon";
import type { W } from "./text";

/** Comments of the owner and of the people who were invited. */
export function NotesPanel({ w, kind, id, canWrite, owner, spot, onClose }: { w: W; kind: string; id: string; canWrite: boolean; owner: boolean; spot: string; onClose: () => void }) {
  const [rows, setRows] = useState<SharedNote[] | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => { listNotes(kind, id, getKey()).then(setRows, () => setFailed(true)); }, [kind, id]);
  useEffect(() => {
    load();
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") load(); }, 30_000);
    return () => window.clearInterval(timer);
  }, [load]);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try { await work(); load(); } catch { setFailed(true); } finally { setBusy(false); }
  };
  return (
    <aside className="bd-ask" aria-label={w.comments}>
      <header><h2>{w.comments}</h2><button type="button" className="bd-icon" onClick={onClose} aria-label={w.close}><Icon name="close" /></button></header>
      <div className="bd-talk">
        {rows && !rows.length && <p className="bd-quiet">{w.noComments}</p>}
        {rows?.map((row) => (
          <article key={row.id} className={`bd-note${row.done ? " is-done" : ""}`}>
            <p><strong>{row.author}</strong> <small>{when(row.at)}</small></p>
            {row.spot && <blockquote>{row.spot}</blockquote>}
            <p>{row.text}</p>
            {canWrite && <div className="bd-row"><button type="button" className="bd-link" disabled={busy} onClick={() => void run(() => finishNote(kind, id, row.id, !row.done, getKey()))}>{row.done ? w.reopen : w.resolve}</button>{(row.mine || owner) && <button type="button" className="bd-link" disabled={busy} onClick={() => void run(() => removeNote(kind, id, row.id, getKey()))}>{w.remove}</button>}</div>}
          </article>
        ))}
        {failed && <p className="bd-warn" role="alert">{w.e_other}</p>}
      </div>
      {canWrite && <form onSubmit={(event) => { event.preventDefault(); if (text.trim()) void run(async () => { await addNote(kind, id, { text: text.trim(), spot }, getKey()); setText(""); }); }}>
        {spot && <p className="bd-quiet">{w.about} {spot}</p>}
        <textarea rows={3} maxLength={2000} value={text} aria-label={w.writeComment} placeholder={w.writeComment} onChange={(event) => setText(event.target.value)} />
        <button type="submit" className="bd-button is-main" disabled={busy || !text.trim()}>{w.send}</button>
      </form>}
    </aside>
  );
}

import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";
import { addNote, finishNote, listNotes, removeNote, type SharedNote } from "../../api";
import { AccessPeople } from "../../components/AccessPeople";
import { type DocVersion, listVersions, nameVersion, type OpenDoc, openVersion, restoreVersion } from "./docsApi";
import { problem, useDocText } from "./text";
import type { Live } from "./Shell";

export function Panel({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const { x } = useDocText();
  return (
    <aside className="docs-panel" aria-label={title}>
      <header><strong>{title}</strong><button type="button" aria-label={x.close} title={x.close} onClick={onClose}>×</button></header>
      {children}
    </aside>
  );
}

/** Asks, shows what NARNA proposes, and changes nothing until the person takes it. */
export function AskPanel<T>(props: { hint: string; about?: ReactNode; first?: string; blocked?: string; ask: (instruction: string) => Promise<T>; show: (out: T) => ReactNode; use: (out: T) => Promise<void>; onClose: () => void }) {
  const { x } = useDocText();
  const [want, setWant] = useState(props.first || "");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<T | null>(null);
  const [error, setError] = useState("");
  const alive = useRef(true);
  const started = useRef(false);

  const send = async () => {
    if (!want.trim() || busy || props.blocked) return;
    setBusy(true);
    setError("");
    setOut(null);
    try {
      const next = await props.ask(want.trim());
      if (alive.current) setOut(next);
    } catch (err) {
      if (alive.current) setError(problem(x, err));
    } finally {
      if (alive.current) setBusy(false);
    }
  };
  useEffect(() => {
    alive.current = true;
    if (props.first && !started.current) {
      started.current = true;
      void send();
    }
    return () => {
      alive.current = false;
    };
  }, []);

  return (
    <Panel title={x.ask} onClose={props.onClose}>
      <form className="docs-ask" onSubmit={(event) => { event.preventDefault(); void send(); }}>
        {props.about}
        <textarea rows={3} maxLength={2000} value={want} placeholder={props.hint} aria-label={props.hint} disabled={busy} autoFocus={!props.first}
          onChange={(event) => setWant(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }} />
        {props.blocked && <p className="docs-hint">{props.blocked}</p>}
        <button type="submit" className="is-main" disabled={busy || !want.trim() || Boolean(props.blocked)}>{busy ? x.working : out === null ? x.send : x.again}</button>
        {error && <p className="docs-bad" role="alert">{error}</p>}
      </form>
      {out !== null && (
        <section className="docs-proposal" aria-live="polite">
          <strong>{x.proposal}</strong>
          <div className="docs-proposal-body">{props.show(out)}</div>
          <p className="docs-hint">{x.check}</p>
          <div className="docs-row">
            <button type="button" className="is-main" onClick={() => { setOut(null); setWant(""); void props.use(out); }}>{x.apply}</button>
            <button type="button" onClick={() => setOut(null)}>{x.drop}</button>
          </div>
        </section>
      )}
    </Panel>
  );
}

export function VersionsPanel(props: { doc: OpenDoc; apiKey: string; live: Live; show: (content: string) => ReactNode; onClose: () => void }) {
  const { x, lang } = useDocText();
  const { doc, apiKey, live } = props;
  const [rows, setRows] = useState<DocVersion[] | null>(null);
  const [open, setOpen] = useState<(DocVersion & { content: string }) | null>(null);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const load = useCallback(() => listVersions(apiKey, doc.id).then(setRows), [apiKey, doc.id]);
  const run = (work: () => Promise<unknown>) => {
    setError("");
    work().catch((err: unknown) => setError(problem(x, err)));
  };
  useEffect(() => run(load), [load]);
  const label = (row: DocVersion) => row.name || { auto: x.auto, ask: x.beforeAsk, restore: x.beforeRestore, conflict: x.conflict, named: x.named }[row.reason];
  const when = (row: DocVersion) => new Date(row.at).toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { dateStyle: "short", timeStyle: "short" });

  return (
    <Panel title={x.versions} onClose={props.onClose}>
      {error && <p className="docs-bad" role="alert">{error}</p>}
      {open ? (
        <section className="docs-proposal">
          <strong>{label(open)}</strong>
          <small>{when(open)}</small>
          <div className="docs-proposal-body">{props.show(open.content)}</div>
          <div className="docs-row">
            <button type="button" className="is-main" onClick={() => run(async () => { await live.save(); live.replaced(await restoreVersion(apiKey, doc.id, open.id)); setOpen(null); await load(); })}>{x.useVersion}</button>
            <button type="button" onClick={() => setOpen(null)}>{x.back}</button>
          </div>
        </section>
      ) : (
        <>
          <form className="docs-row" onSubmit={(event) => { event.preventDefault(); if (name.trim()) run(async () => { await live.save(); await nameVersion(apiKey, doc.id, name.trim()); setName(""); await load(); }); }}>
            <input value={name} maxLength={80} placeholder={x.nameHint} aria-label={x.nameHint} onChange={(event) => setName(event.target.value)} />
            <button type="submit" disabled={!name.trim()}>{x.keep}</button>
          </form>
          {rows?.length === 0 && <p className="docs-hint">{x.versionsEmpty}</p>}
          <ul className="docs-versions">
            {rows?.map((row) => <li key={row.id}><button type="button" onClick={() => run(async () => setOpen(await openVersion(apiKey, doc.id, row.id)))}><span>{label(row)}</span><small>{when(row)}</small></button></li>)}
          </ul>
        </>
      )}
    </Panel>
  );
}

/** Who may open this document, and links to invite more people. */
export function PeoplePanel({ doc, apiKey, onClose }: { doc: OpenDoc; apiKey: string; onClose: () => void }) {
  const { x } = useDocText();
  return <Panel title={x.people} onClose={onClose}><div className="docs-people share-app"><AccessPeople kind="doc" id={doc.id} apiKey={apiKey} /></div></Panel>;
}

/** Comments by everybody who may open the document. A new one keeps the words or cells that are selected. */
export function NotesPanel({ doc, apiKey, spot, onClose }: { doc: OpenDoc; apiKey: string; spot: string; onClose: () => void }) {
  const { x, lang } = useDocText();
  const [notes, setNotes] = useState<SharedNote[] | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await work();
      setNotes(await listNotes("doc", doc.id, apiKey));
    } catch (err) {
      setError(problem(x, err));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => void run(async () => undefined), [doc.id, apiKey]);
  const may = doc.role !== "view";
  return (
    <Panel title={x.notes} onClose={onClose}>
      {may && (
        <form className="docs-ask" onSubmit={(event) => { event.preventDefault(); if (text.trim()) void run(async () => { await addNote("doc", doc.id, { text: text.trim(), spot }, apiKey); setText(""); }); }}>
          {spot && <p className="docs-hint">{x.noteAt}: “{spot.slice(0, 120)}”</p>}
          <textarea rows={3} maxLength={2000} value={text} placeholder={x.noteHint} aria-label={x.noteHint} onChange={(event) => setText(event.target.value)} />
          <button type="submit" className="is-main" disabled={busy || !text.trim()}>{x.noteSend}</button>
        </form>
      )}
      {error && <p className="docs-bad" role="alert">{error}</p>}
      {notes?.length === 0 && <p className="docs-hint">{x.notesEmpty}</p>}
      <ul className="docs-notes">
        {notes?.map((note) => (
          <li key={note.id} className={note.done ? "is-done" : undefined}>
            <small>{note.author} · {new Date(note.at).toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { dateStyle: "short", timeStyle: "short" })}</small>
            {note.spot && <q>{note.spot}</q>}
            <p>{note.text}</p>
            {may && (
              <div className="docs-row">
                <button type="button" disabled={busy} onClick={() => void run(() => finishNote("doc", doc.id, note.id, !note.done, apiKey))}>{note.done ? x.noteOpen : x.noteDone}</button>
                {(note.mine || doc.role === "owner") && <button type="button" disabled={busy} onClick={() => void run(() => removeNote("doc", doc.id, note.id, apiKey))}>{x.noteDrop}</button>}
              </div>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

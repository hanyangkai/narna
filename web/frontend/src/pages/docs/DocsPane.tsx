import { type DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { createDoc, type DocKind, FILE_TYPES, importDoc, type LeftOut, listDocs, type LiveDoc, openDoc, type OpenDoc, removeDoc, saveDoc } from "./docsApi";
import DocEditor from "./DocEditor";
import SheetEditor from "./SheetEditor";
import { Item, Menu } from "./Shell";
import { problem, put, useDocText } from "./text";
import "./docs.css";

function OneDoc({ apiKey, id }: { apiKey: string; id: string }) {
  const { x } = useDocText();
  const [doc, setDoc] = useState<OpenDoc | null>(null);
  const [error, setError] = useState("");
  const location = useLocation();
  const navigate = useNavigate();
  // What the person asked on the list page, or what their file held that is missing here. Only once, not again after a reload.
  const [{ ask: first, left: missing }] = useState(() => (location.state as { ask?: string; left?: LeftOut } | null) || {});
  const [left, setLeft] = useState(missing);
  const load = useCallback(() => {
    setError("");
    openDoc(apiKey, id).then(setDoc).catch((err: unknown) => setError(problem(x, err)));
  }, [apiKey, id]);
  useEffect(() => {
    load();
    if (first || missing) navigate(location.pathname, { replace: true, state: null });
  }, [load]);
  if (error) return <div className="app-panel"><p role="alert">{error}</p><div className="docs-row"><button type="button" onClick={load}>{x.retry}</button><Link to="/documents">{x.backToList}</Link></div></div>;
  if (!doc) return <div className="app-panel"><p className="app-muted" aria-live="polite">{x.loading}</p></div>;
  if (doc.trashed) return <div className="app-panel"><p>{x.gone}</p><div className="docs-row"><button type="button" className="is-main" onClick={() => void saveDoc(apiKey, id, { trashed: false }).then(load).catch((err: unknown) => setError(problem(x, err)))}>{x.restore}</button><Link to="/documents">{x.backToList}</Link></div></div>;
  const Editor = doc.kind === "sheet" ? SheetEditor : DocEditor;
  const what = left ? [left.pictures && put(x.leftPictures, left.pictures), left.rows && x.leftRows, left.values && put(x.leftValues, left.values)].filter(Boolean).join("; ") : "";
  return (
    <>
      {what && <p className="docs-note" role="status">{put(x.leftOut, what)} <button type="button" onClick={() => setLeft(undefined)}>{x.close}</button></p>}
      <Editor key={doc.id} doc={doc} apiKey={apiKey} first={first} />
    </>
  );
}

export default function DocsPane({ apiKey, docId }: { apiKey: string; docId?: string }) {
  return docId ? <OneDoc key={docId} apiKey={apiKey} id={docId} /> : <DocList apiKey={apiKey} />;
}

function DocList({ apiKey }: { apiKey: string }) {
  const { x, lang } = useDocText();
  const navigate = useNavigate();
  const [docs, setDocs] = useState<LiveDoc[] | null>(null);
  const [trash, setTrash] = useState(false);
  const [want, setWant] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(() => listDocs(apiKey, trash).then(setDocs), [apiKey, trash]);
  const run = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (err) {
      setError(problem(x, err));
    } finally {
      setBusy(false);
    }
  };
  useEffect(() => {
    setDocs(null);
    void run(load);
  }, [load]);

  const make = (kind: DocKind, ask?: string) => run(async () => navigate(`/documents/${(await createDoc(apiKey, { kind })).id}`, { state: ask ? { ask } : null }));
  const picker = useRef<HTMLInputElement>(null);
  const [reading, setReading] = useState("");
  const [over, setOver] = useState(false);
  const upload = (file?: File) => {
    if (!file || reading) return; // not "busy": a file dropped while the list still loads would be lost without a word
    setReading(file.name);
    void run(async () => {
      const { doc, left } = await importDoc(apiKey, file);
      navigate(`/documents/${doc.id}`, { state: { left } });
    }).finally(() => setReading(""));
  };
  const holdsFile = (event: DragEvent) => !trash && event.dataTransfer.types.includes("Files");
  const name = (doc: LiveDoc) => doc.title || (doc.kind === "sheet" ? x.untitledSheet : x.untitledDoc);
  const when = (iso: string) => new Date(iso).toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { dateStyle: "short", timeStyle: "short" });

  return (
    <div className="app-panel"
      onDragOver={(event) => { if (holdsFile(event)) { event.preventDefault(); setOver(true); } }}
      onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setOver(false); }}
      onDrop={(event) => { if (holdsFile(event)) { event.preventDefault(); setOver(false); upload(event.dataTransfer.files[0]); } }}>
      {over && <div className="docs-drop" aria-hidden="true">{x.dropHere}</div>}
      <div className="app-panel-inner app-panel-wide docs-list">
        <div className="docs-list-head">
          <h2>{trash ? x.trash : x.title}</h2>
          <div className="docs-row">
            {!trash && <button type="button" disabled={busy} onClick={() => void make("doc")}>+ {x.newDoc}</button>}
            {!trash && <button type="button" disabled={busy} onClick={() => void make("sheet")}>+ {x.newSheet}</button>}
            {!trash && <button type="button" disabled={busy} onClick={() => picker.current?.click()}>↑ {x.upload}</button>}
            <input ref={picker} type="file" hidden accept={FILE_TYPES} aria-label={x.upload} onChange={(event) => { upload(event.target.files?.[0]); event.target.value = ""; }} />
            <button type="button" className="is-plain" onClick={() => setTrash(!trash)}>{trash ? x.backToList : x.trash}</button>
          </div>
        </div>
        {!trash && <p className="docs-hint" role="status">{reading ? put(x.uploading, reading) : x.uploadHint}</p>}
        {!trash && (
          <form className="docs-new" onSubmit={(event) => { event.preventDefault(); if (want.trim()) void make("doc", want.trim()); }}>
            <label htmlFor="docs-want">{x.askNew}</label>
            <textarea id="docs-want" rows={2} maxLength={2000} value={want} placeholder={x.askNewHint} onChange={(event) => setWant(event.target.value)} />
            <div className="docs-ideas">{x.ideas.map((idea) => <button key={idea} type="button" onClick={() => setWant(idea)}>{idea}</button>)}</div>
            <div className="docs-row">
              <button type="submit" className="is-main" disabled={busy || !want.trim()}>{x.makeDoc}</button>
              <button type="button" disabled={busy || !want.trim()} onClick={() => void make("sheet", want.trim())}>{x.makeSheet}</button>
            </div>
          </form>
        )}
        {error && <p className="docs-bad" role="alert">{error} <button type="button" onClick={() => void run(load)}>{x.retry}</button></p>}
        {docs?.length === 0 && <p className="app-muted">{trash ? x.emptyTrash : x.empty}</p>}
        <ul className="docs-items">
          {docs?.map((doc) => (
            <li key={doc.id}>
              <span className={`docs-kind is-${doc.kind}`} aria-hidden="true">{doc.kind === "sheet" ? "▦" : "≣"}</span>
              {trash ? <span className="docs-item"><strong>{name(doc)}</strong></span> : (
                <Link to={`/documents/${doc.id}`} className="docs-item"><strong>{name(doc)}</strong><small>{doc.kind === "sheet" ? x.sheet : x.doc} · {put(x.edited, when(doc.updatedAt))}{doc.from && ` · ${put(x.from, doc.from)}`}</small></Link>
              )}
              {trash ? (
                <div className="docs-row">
                  <button type="button" onClick={() => void run(async () => { await saveDoc(apiKey, doc.id, { trashed: false }); await load(); })}>{x.restore}</button>
                  <button type="button" className="is-plain" onClick={() => { if (window.confirm(put(x.foreverAsk, name(doc)))) void run(async () => { await removeDoc(apiKey, doc.id); await load(); }); }}>{x.forever}</button>
                </div>
              ) : (
                <Menu label="⋯" title={x.more}>
                  <Item onClick={() => void run(async () => { await createDoc(apiKey, { copyOf: doc.id, title: put(x.copyOf, name(doc)) }); await load(); })}>{x.copy}</Item>
                  {doc.role === "owner" && <Item onClick={() => void run(async () => { await saveDoc(apiKey, doc.id, { trashed: true }); await load(); })}>{x.toTrash}</Item>}
                </Menu>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

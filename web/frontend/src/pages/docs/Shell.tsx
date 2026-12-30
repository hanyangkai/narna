import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { type OpenDoc, saveDoc } from "./docsApi";
import { problem, useDocText } from "./text";
import type { useLiveDoc } from "./useLiveDoc";

export type Live = ReturnType<typeof useLiveDoc>;

/** A button that opens a short list. It closes on a choice, a click elsewhere, or Escape. */
export function Menu({ label, title, children, className = "" }: { label: ReactNode; title?: string; children: ReactNode; className?: string }) {
  const [open, setOpen] = useState(false);
  const [side, setSide] = useState<{ top: number; left: number }>({ top: 0, left: 0 });
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (event: Event) => {
      if (event instanceof KeyboardEvent ? event.key === "Escape" : !box.current?.contains(event.target as Node)) setOpen(false);
    };
    window.addEventListener("pointerdown", away);
    window.addEventListener("keydown", away);
    return () => {
      window.removeEventListener("pointerdown", away);
      window.removeEventListener("keydown", away);
    };
  }, [open]);
  const flip = (button: HTMLElement) => {
    // Fixed, because the toolbar scrolls sideways on a phone and would cut the list off.
    const place = button.getBoundingClientRect();
    setSide({ top: place.bottom + 4, left: Math.max(8, Math.min(place.left, window.innerWidth - 248)) });
    setOpen(!open);
  };
  return (
    <div className={`docs-menu ${className}`} ref={box}>
      <button type="button" title={title} aria-label={title} aria-haspopup="menu" aria-expanded={open} onMouseDown={(event) => event.preventDefault()} onClick={(event) => flip(event.currentTarget)}>{label}</button>
      {open && <div className="docs-menu-list" role="menu" style={side} onMouseDown={(event) => event.preventDefault()} onClick={() => setOpen(false)}>{children}</div>}
    </div>
  );
}

export const Item = ({ onClick, children, on }: { onClick: () => void; children: ReactNode; on?: boolean }) => (
  <button type="button" role="menuitem" className={on ? "is-on" : undefined} onClick={onClick}>{children}</button>
);

/** Name, save state, and the buttons that both editors have. */
export function DocHead(props: { doc: OpenDoc; title: string; onTitle: (title: string) => void; apiKey: string; live: Live; files: Array<{ label: string; get: () => Promise<void> }>; panel: string; onPanel: (panel: "" | "ask" | "versions") => void }) {
  const { x } = useDocText();
  const { doc, live } = props;
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const words = { saved: x.saved, unsaved: x.unsaved, saving: x.saving, offline: x.offline, tooLarge: x.tooLarge, gone: x.gone }[live.state];
  const serious = live.state === "offline" || live.state === "tooLarge" || live.state === "gone";

  const rename = () => {
    if (draft === null) return;
    const title = draft.trim();
    if (title !== props.title) {
      props.onTitle(title);
      saveDoc(props.apiKey, doc.id, { title }).catch((err: unknown) => setError(problem(x, err)));
    }
    setDraft(null);
  };
  const download = async (get: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await live.save();
      await get();
    } catch (err) {
      setError(problem(x, err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <header className="docs-head">
        <Link to="/documents" className="docs-back" aria-label={x.backToList} title={x.backToList}>←</Link>
        <input className="docs-name" value={draft ?? props.title} maxLength={160} placeholder={doc.kind === "sheet" ? x.untitledSheet : x.untitledDoc} aria-label={x.name}
          onChange={(event) => setDraft(event.target.value)} onBlur={rename} onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); }} />
        {!serious && <span className="docs-state" role="status">{words}</span>}
        <div className="docs-head-actions">
          <button type="button" className="is-main" aria-pressed={props.panel === "ask"} onClick={() => props.onPanel(props.panel === "ask" ? "" : "ask")}>{x.ask}</button>
          <button type="button" aria-pressed={props.panel === "versions"} onClick={() => props.onPanel(props.panel === "versions" ? "" : "versions")}>{x.versions}</button>
          <Menu label={busy ? "…" : x.download} title={x.download}>
            {props.files.map((file) => <Item key={file.label} onClick={() => void download(file.get)}>{file.label}</Item>)}
          </Menu>
        </div>
      </header>
      {serious && <p className="docs-note is-bad" role="alert">{words}</p>}
      {live.clash && <p className="docs-note" role="alert">{x.clash} <button type="button" onClick={live.dismissClash}>{x.close}</button></p>}
      {error && <p className="docs-note is-bad" role="alert">{error}</p>}
    </>
  );
}

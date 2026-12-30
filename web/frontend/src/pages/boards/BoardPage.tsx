import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AccessPeople } from "../../components/AccessPeople";
import { getKey } from "../shop/shopApi";
import { AskPanel } from "./AskPanel";
import { Dashboard, useSources, when } from "./Dashboard";
import { Dialog } from "./Dialog";
import { Editor } from "./Editor";
import { Icon } from "./Icon";
import { NotesPanel } from "./NotesPanel";
import { Present } from "./Present";
import { askChange, BoardError, goBack, listVersions, powerpoint, say, type Version } from "./boardsApi";
import { dashboardOps, dashboardSlides } from "./data";
import { forgetWidths, fontOf, pageOps, paperOf } from "./draw";
import { download, pdf, png, sheetOf, type Sheet } from "./exporting";
import type { CanvasDoc, DashDoc } from "./model";
import { useWords } from "./text";
import { useBoard } from "./useBoard";
import "../app/app.css";
import "./boards.css";

export function appTheme(): "light" | "dark" {
  const kept = localStorage.getItem("narna_app_theme");
  return kept === "dark" || kept === "light" ? kept : window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export default function BoardPage() {
  const { boardId = "" } = useParams();
  return <Open key={boardId} id={boardId} />;
}

function Open({ id }: { id: string }) {
  const { w, lang } = useWords();
  const open = useBoard(id);
  const { board, state } = open;
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [pageId, setPageId] = useState("");
  const [side, setSide] = useState<"ask" | "notes" | null>(null);
  const [inviting, setInviting] = useState(false);
  const [working, setWorking] = useState(false);
  const role = board?.role || "owner";
  const canEdit = role === "owner" || role === "edit";
  // Nothing on the page changes while NARNA works on it, or for a guest who may only look.
  const locked = working || !canEdit;
  const [presenting, setPresenting] = useState<{ sheets: Sheet[]; notes: string[]; start: number } | null>(null);
  const [menu, setMenu] = useState(false);
  const [busy, setBusy] = useState(false);
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [notice, setNotice] = useState("");
  const [, again] = useState(0);
  const live = useSources(board?.kind === "dashboard" ? (board.doc as DashDoc) : null, id);
  const menuBox = useRef<HTMLDivElement>(null);

  // Text is measured to break its lines, so it is measured again once the font is here.
  useEffect(() => {
    void Promise.all([fontOf(20), fontOf(20, true)].map((font) => document.fonts.load(font, "Tiếng Việt"))).then(() => { forgetWidths(); again((n) => n + 1); }, () => undefined);
  }, []);
  const heading = board && (board.title || w[board.kind]);
  useEffect(() => { if (heading) document.title = `${heading} · NARNA`; }, [heading]);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => setNotice(""), 7000);
    return () => window.clearTimeout(timer);
  }, [notice]);
  useEffect(() => {
    if (!menu) return;
    const out = (event: PointerEvent) => { if (!menuBox.current?.contains(event.target as Node)) setMenu(false); };
    window.addEventListener("pointerdown", out);
    return () => window.removeEventListener("pointerdown", out);
  }, [menu]);
  const keys = useRef<(event: KeyboardEvent) => void>(() => undefined);
  useLayoutEffect(() => {
    keys.current = (event) => {
      const cmd = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      if (cmd && key === "s") { event.preventDefault(); void open.save(); return; }
      if (locked || document.querySelector("[data-board-dialog]") || (event.target instanceof HTMLElement && /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName))) return;
      if (cmd && (key === "y" || (key === "z" && event.shiftKey))) { event.preventDefault(); open.redo(); } else if (cmd && key === "z") { event.preventDefault(); open.undo(); }
    };
  });
  useEffect(() => {
    const on = (event: KeyboardEvent) => keys.current(event);
    window.addEventListener("keydown", on);
    return () => window.removeEventListener("keydown", on);
  }, []);

  const theme = appTheme();
  if (!board) {
    return (
      <div className="narna-app bd-page" data-theme={theme}>
        <div className="bd-empty">
          {open.error ? <><p role="alert">{open.error instanceof BoardError && ["not_found", "login"].includes(open.error.code) ? say(open.error, lang) : w.loadFailed}</p><div className="bd-row"><Link className="bd-button" to="/boards">{w.back}</Link><button type="button" className="bd-button is-main" onClick={() => void open.load()}>{w.retry}</button></div></> : <p role="status">{w.loading}</p>}
        </div>
      </div>
    );
  }

  const dash = board.kind === "dashboard" ? (board.doc as DashDoc) : null;
  const canvas = dash ? null : (board.doc as CanvasDoc);
  const free = board.kind === "whiteboard";
  const page = canvas?.pages.find((row) => row.id === pageId) || canvas?.pages[0];
  const title = board.title || w[board.kind];
  const stamp = dash ? [dash.sources.some((source) => source.kind === "shop") ? `${w.live}, ${dash.sources.find((source) => source.kind === "shop")!.days} ${w.days}` : "", `${w.updated} ${when(new Date().toISOString())}`].filter(Boolean).join(" · ") : "";

  // What a comment is about: the page, and the words of what is selected.
  const about = dash ? dash.widgets.find((row) => picked.has(row.id))?.title : page!.items.map((item) => (picked.has(item.id) && "text" in item ? item.text : "")).filter(Boolean).join(" ").slice(0, 120);
  const spot = [canvas && canvas.pages.length > 1 ? `${w.pages} ${canvas.pages.indexOf(page!) + 1}` : "", about].filter(Boolean).join(": ");

  const sheets = (): Sheet[] => {
    if (dash) { const made = dashboardOps(title, dash, live.sources, lang, stamp); return [{ ops: made.ops, box: { x: 0, y: 0, w: made.w, h: made.h }, paper: dash.theme.bg }]; }
    return canvas!.pages.map((row) => sheetOf(row, canvas!, free, lang));
  };
  const save = async (kind: "png" | "pdf" | "pptx") => {
    setMenu(false);
    setBusy(true);
    try {
      if (kind === "pptx") {
        if (!dash) await open.save();
        download(await powerpoint(id, dash ? dashboardSlides(title, dash, live.sources, lang, stamp) : (open.latest()!.doc as CanvasDoc)), `${title}.pptx`);
      } else if (kind === "pdf") download(await pdf(sheets()), `${title}.pdf`);
      else {
        const at = canvas ? canvas.pages.indexOf(page!) : 0;
        download(await png(sheets()[at]), `${title}${canvas && canvas.pages.length > 1 ? ` ${at + 1}` : ""}.png`);
      }
    } catch (problem) { setNotice(say(problem, lang)); } finally { setBusy(false); }
  };

  const present = () => {
    setPicked(new Set());
    if (dash) { setPresenting({ sheets: [], notes: [], start: 0 }); return; }
    const frames = free ? page!.items.filter((item) => item.type === "frame") : [];
    if (frames.length) {
      // On a whiteboard each section is one stop, read left to right.
      const ops = pageOps(page!, canvas!.theme, lang);
      const stops = frames.map((frame) => (frame.type === "frame" ? { x: frame.x - 40, y: frame.y - 60, w: frame.w + 80, h: frame.h + 100 } : { x: 0, y: 0, w: 1, h: 1 })).sort((a, b) => (Math.abs(a.y - b.y) > 120 ? a.y - b.y : a.x - b.x));
      setPresenting({ sheets: [sheetOf(page!, canvas!, true, lang), ...stops.map((box) => ({ ops, box, paper: paperOf(page!, canvas!.theme) }))], notes: [], start: 0 });
    } else setPresenting({ sheets: sheets(), notes: canvas!.pages.map((row) => row.notes), start: canvas!.pages.indexOf(page!) });
  };

  return (
    <div className={`narna-app bd-page${side ? " is-asking" : ""}`} data-theme={theme}>
      <header className="bd-top">
        <Link to="/boards" className="bd-icon" aria-label={w.back} title={w.back}><Icon name="back" /></Link>
        <input className="bd-title" aria-label={w.name} value={board.title} maxLength={120} placeholder={w[board.kind]} disabled={locked} onChange={(event) => open.rename(event.target.value)} onKeyDown={(event) => event.key === "Enter" && event.currentTarget.blur()} />
        <span className={`bd-state is-${state}`} role="status">{!canEdit ? `${w.viewing} · ${w[`role_${role}`]}` : state === "saved" ? w.saved : state === "saving" ? w.saving : state === "unsaved" ? (navigator.onLine ? w.saving : w.unsaved) : ""}</span>
        {canEdit && <>
          <button type="button" className="bd-icon" onClick={open.undo} disabled={locked || !open.steps.undo} aria-label={w.undo} title={w.undo}><Icon name="undo" /></button>
          <button type="button" className="bd-icon bd-redo" onClick={open.redo} disabled={locked || !open.steps.redo} aria-label={w.redo} title={w.redo}><Icon name="redo" /></button>
          <button type="button" className="bd-icon bd-history" onClick={() => { setVersions([]); void open.save().then(() => listVersions(id)).then(setVersions, (problem) => { setVersions(null); setNotice(say(problem, lang)); }); }} disabled={locked} aria-label={w.history} title={w.history}><Icon name="clock" /></button>
        </>}
        <div className="bd-menu" ref={menuBox}>
          <button type="button" className="bd-button" disabled={busy} aria-expanded={menu} aria-haspopup="menu" onClick={() => setMenu(!menu)}><Icon name="down" size={18} /><span>{busy ? w.exporting : w.exportAs}</span></button>
          {menu && <div className="bd-pop" role="menu"><button type="button" role="menuitem" onClick={() => void save("pptx")}>{w.pptx}</button><button type="button" role="menuitem" onClick={() => void save("pdf")}>{w.pdf}</button><button type="button" role="menuitem" onClick={() => void save("png")}>{dash || free ? w.pngAll : w.pngPage}</button></div>}
        </div>
        {role === "owner" && <button type="button" className="bd-icon" onClick={() => setInviting(true)} aria-label={w.invite} title={w.invite}><Icon name="people" /></button>}
        <button type="button" className={`bd-icon${side === "notes" ? " is-on" : ""}`} aria-pressed={side === "notes"} onClick={() => setSide(side === "notes" ? null : "notes")} aria-label={w.comments} title={w.comments}><Icon name="talk" /></button>
        {canEdit && <button type="button" className={`bd-button${side === "ask" ? " is-on" : ""}`} aria-pressed={side === "ask"} onClick={() => setSide(side === "ask" ? null : "ask")}><Icon name="star" size={18} /><span>{w.narna}</span></button>}
        {board.kind !== "design" && <button type="button" className="bd-button is-main" onClick={present}><Icon name="play" size={16} /><span>{w.present}</span></button>}
      </header>
      {state === "conflict" && <div className="bd-banner" role="alert"><span>{w.conflict}</span><button type="button" className="bd-button" onClick={() => void open.load()}>{w.loadNew}</button><button type="button" className="bd-button is-main" onClick={() => void open.keepMine()}>{w.keepMine}</button></div>}
      {state === "too_large" && <div className="bd-banner" role="alert">{w.readFull}</div>}
      {notice && <div className="bd-toast" role="alert"><span>{notice}</span><button type="button" className="bd-icon" aria-label={w.close} onClick={() => setNotice("")}><Icon name="close" size={16} /></button></div>}
      <main className="bd-body">
        {dash ? <Dashboard doc={dash} shops={open.shops} live={live} lang={lang} w={w} still={locked} fixed={!canEdit} own={role === "owner"} picked={picked} setPicked={setPicked} onDoc={open.change} onError={setNotice} />
          : <Editor doc={canvas!} free={free} speaker={board.kind === "slides"} themes={open.themes} lang={lang} w={w} locked={locked} pageId={page!.id} setPageId={setPageId} picked={picked} setPicked={setPicked} onDoc={open.change} onError={setNotice} />}
        {side === "ask" && canEdit && <AskPanel w={w} lang={lang} dash={Boolean(dash)} picked={picked} locked={working} onClose={() => setSide(null)} onAsk={async (ask) => {
          setWorking(true);
          try {
            await open.save();
            const made = await askChange(id, { ask, baseVersion: open.latest()!.version, pageId: page?.id, selected: [...picked] });
            open.take(made.board);
            const ids = new Set(dash ? (made.board.doc as DashDoc).widgets.map((row) => row.id) : (made.board.doc as CanvasDoc).pages.flatMap((row) => row.items.map((item) => item.id)));
            setPicked(new Set([...picked].filter((one) => ids.has(one))));
            return made.say;
          } finally { setWorking(false); }
        }} />}
        {side === "notes" && <NotesPanel w={w} kind={board.kind} id={id} canWrite={role !== "view"} owner={role === "owner"} spot={spot} onClose={() => setSide(null)} />}
      </main>
      {inviting && <Dialog title={w.invite} closeLabel={w.close} onClose={() => setInviting(false)}><p className="bd-quiet">{w.inviteNote}</p><div className="bd-invite"><AccessPeople kind={board.kind} id={id} apiKey={getKey()} /></div></Dialog>}
      {versions && <Dialog title={w.history} closeLabel={w.close} onClose={() => setVersions(null)}>
        <p className="bd-quiet">{w.historyNote}</p>
        {!versions.length && <p>{w.noHistory}</p>}
        <ul className="bd-sources">{versions.map((row) => <li key={row.id}><strong>{when(row.at)}</strong><span className="bd-quiet">{w[`reason_${row.reason}`]}</span><button type="button" className="bd-button" onClick={() => { void goBack(id, row.id, open.latest()!.version).then((next) => { open.take(next); setPicked(new Set()); setVersions(null); }, (problem) => { setVersions(null); setNotice(say(problem, lang)); }); }}>{w.restore}</button></li>)}</ul>
      </Dialog>}
      {presenting && <Present {...presenting} w={w} onClose={(at) => { if (canvas && !free) setPageId(canvas.pages[at]?.id || page!.id); setPresenting(null); }}>
        {dash && <><h1>{title}</h1><Dashboard doc={dash} shops={open.shops} live={live} lang={lang} w={w} still fixed={!canEdit} own={role === "owner"} picked={new Set()} setPicked={() => undefined} onDoc={open.change} onError={setNotice} /></>}
      </Present>}
    </div>
  );
}

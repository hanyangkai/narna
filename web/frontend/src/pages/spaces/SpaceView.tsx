import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";
import { setAppInvitedOnly, switchSharedApp, type SharedApp } from "../../api";
import { AccessPeople } from "../../components/AccessPeople";
import { AppAnswers } from "../../components/AppAnswers";
import { AppLinks, AppRows, AppVersions } from "../../components/ShareApp";
import { copyText } from "../../lib/copyText";
import { Dialog } from "../boards/Dialog";
import { SpaceFrame, type Spot } from "./SpaceFrame";
import { changeSpace, makeSpace, openSpace, removeSpace, type OpenSpace, type Space } from "./spacesApi";
import { useSpaceWords } from "./text";
import "./spaces.css";

type Panel = "rename" | "data" | "share" | "links" | "versions" | "team" | "remove";

/** One page inside NARNA: the chat about it on the left, the page on the right, everything to manage it under •••. */
export function SpaceView({ id, apiKey, changes, chat, chatOpen, setChatOpen, onOpened, onDrawer, onTell, onListChanged }: {
  id: string; apiKey: string; changes: number; chat: ReactNode; chatOpen: boolean; setChatOpen: (open: boolean) => void;
  onOpened: (sessionId: string) => void; onDrawer: () => void; onTell: (text: string) => void; onListChanged: () => void;
}) {
  const w = useSpaceWords();
  const go = useNavigate();
  const [open, setOpen] = useState<OpenSpace | null>(null);
  const [problem, setProblem] = useState<"" | "gone" | "failed">("");
  const [round, setRound] = useState(0);
  const [touched, setTouched] = useState(0);
  const [menu, setMenu] = useState(false);
  const [panel, setPanel] = useState<Panel | null>(null);
  const [picking, setPicking] = useState(false);
  const [full, setFull] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const menuBox = useRef<HTMLDivElement>(null);

  // The assistant may have written a new version. The page is asked for again, and loads again only when it is another one.
  useEffect(() => {
    let gone = false;
    openSpace(id, apiKey).then((found) => {
      if (gone) return;
      setProblem("");
      setOpen((now) => (now && now.space.id === id && now.space.updatedAt === found.space.updatedAt ? { ...now, space: found.space, sessionId: found.sessionId } : found));
      if (found.sessionId) onOpened(found.sessionId);
    }).catch((err) => { if (!gone) setProblem(err instanceof Error && err.message.includes("not found") ? "gone" : "failed"); });
    return () => { gone = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- onOpened only sets state of the parent
  }, [id, apiKey, changes, round]);

  useEffect(() => {
    if (!menu && !full && !picking) return;
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") { setMenu(false); setFull(false); setPicking(false); } };
    const press = (event: PointerEvent) => { if (!menuBox.current?.contains(event.target as Node)) setMenu(false); };
    window.addEventListener("keydown", key);
    window.addEventListener("pointerdown", press);
    return () => { window.removeEventListener("keydown", key); window.removeEventListener("pointerdown", press); };
  }, [menu, full, picking]);

  const put = (space: Space) => { setOpen((now) => now && { ...now, space }); onListChanged(); };
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError("");
    try {
      await work();
    } catch (err) {
      setError(err instanceof Error && err.message.includes("apps for one account") ? w.full50 : err instanceof Error && err.message.includes("paused for a check") ? w.paused : w.failedAction);
    } finally {
      setBusy(false);
    }
  };
  const show = (next: Panel) => { setMenu(false); setError(""); setPanel(next); };
  const again = () => { setMenu(false); setOpen(null); setRound((n) => n + 1); };
  const picked = (spot: Spot) => { setPicking(false); onTell(`${w.at}: ${spot.text || spot.tag}\n\`${spot.code.replace(/`/g, "'")}\`\n`); };

  const space = open?.space;
  const item = (label: string, act: () => void, danger = false) => <button type="button" role="menuitem" className={danger ? "is-danger" : undefined} disabled={busy} onClick={act}>{label}</button>;
  return (
    <div className={`sp-view${chatOpen ? " is-chat" : ""}${full ? " is-full" : ""}`}>
      <header className="sp-top">
        <button type="button" className="app-icon app-drawer-btn" onClick={onDrawer} aria-label={w.nav}>☰</button>
        <button type="button" className="sp-side" aria-pressed={chatOpen} onClick={() => setChatOpen(!chatOpen)} aria-label={chatOpen ? w.chatHide : w.chatShow} title={chatOpen ? w.chatHide : w.chatShow}>
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3" /><path d="M9.5 4v16" /></svg>
        </button>
        <h1>{space ? <><span aria-hidden="true">{space.icon}</span> {space.title}</> : w.title}</h1>
        {full && <button type="button" className="app-card-action" onClick={() => setFull(false)}>{w.small}</button>}
        {space && (
          <div className="sp-menu-box" ref={menuBox}>
            <button type="button" className="sp-side" aria-label={w.menu} aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>•••</button>
            {menu && (
              <div className="sp-menu" role="menu" aria-label={w.menu}>
                {space.mine && item(w.rename, () => show("rename"))}
                {space.mine && item(space.pinned ? w.unpin : w.pin, () => { setMenu(false); void run(async () => put(await changeSpace(id, { pinned: !space.pinned }, apiKey))); })}
                {item(w.point, () => { setMenu(false); setPicking(true); })}
                <hr />
                {item(w.data, () => show("data"))}
                {item(w.links, () => show("links"))}
                {item(w.versions, () => show("versions"))}
                <hr />
                {space.mine && item(w.share, () => show("share"))}
                {space.mine && (space.team ? item(w.forMe, () => { setMenu(false); void run(async () => put(await changeSpace(id, { team: false }, apiKey))); }) : item(w.forTeam, () => show("team")))}
                <hr />
                {item(w.copy, () => { setMenu(false); void run(async () => { const made = await makeSpace({ copyOf: id }, apiKey); onListChanged(); go(`/spaces/${made.id}`); }); })}
                {item(w.full, () => { setMenu(false); setFull(true); })}
                {item(w.reload, again)}
                {space.mine && item(w.remove, () => show("remove"), true)}
              </div>
            )}
          </div>
        )}
        <Link className="sp-side" to="/spaces" aria-label={w.back} title={w.back}>✕</Link>
      </header>
      {error && !panel && <p className="sp-problem" role="alert">{error}</p>}
      <div className="sp-body">
        <section className="sp-chat">{chat}</section>
        <section className="sp-page">
          {picking && <p className="sp-hint" role="status">{w.pointing} <button type="button" className="app-card-action" onClick={() => setPicking(false)}>{w.cancel}</button></p>}
          {problem ? <p className="sp-wait" role="alert">{problem === "gone" ? w.gone : w.failed} {problem === "gone" ? <Link to="/spaces">{w.back}</Link> : <button type="button" className="app-card-action" onClick={again}>{w.retry}</button>}</p>
            : !open || open.space.id !== id ? <p className="sp-wait">{w.loading}</p>
              : <SpaceFrame key={open.frame} id={id} title={open.space.title} src={open.frame} apiKey={apiKey} picking={picking} changes={changes + touched} onTell={onTell} onGo={go} onPicked={picked} />}
        </section>
      </div>

      {space && panel && (
        <Dialog title={{ rename: w.rename, data: w.data, share: w.share, links: w.links, versions: w.versions, team: w.forTeam, remove: w.remove }[panel]} closeLabel={w.close} onClose={() => { if (panel === "data") setTouched((n) => n + 1); setPanel(null); }} wide={panel === "data"}
          foot={panel === "team" ? <button type="button" className="bd-button is-main" disabled={busy} onClick={() => void run(async () => { put(await changeSpace(id, { team: true }, apiKey)); setPanel(null); })}>{w.teamOk}</button>
            : panel === "remove" ? <><button type="button" className="bd-button" onClick={() => setPanel(null)}>{w.cancel}</button><button type="button" className="bd-button is-danger" disabled={busy} onClick={() => void run(async () => { await removeSpace(id, apiKey); onListChanged(); go("/spaces"); })}>{w.remove}</button></> : undefined}>
          {error && <p className="sp-problem" role="alert">{error}</p>}
          <div className="share-app sp-panel">
            {panel === "rename" && <Rename space={space} busy={busy} onSave={(title, icon) => void run(async () => { put(await changeSpace(id, { title, icon }, apiKey)); setPanel(null); })} />}
            {panel === "data" && <AppRows app={space.app} apiKey={apiKey} />}
            {panel === "links" && <AppLinks app={space.app} apiKey={apiKey} />}
            {panel === "versions" && <AppVersions app={space.app} apiKey={apiKey} onChange={() => { setPanel(null); again(); }} />}
            {panel === "share" && <Share space={space} apiKey={apiKey} busy={busy} onSet={(work) => void run(async () => { await work(); setRound((n) => n + 1); onListChanged(); })} />}
            {panel === "team" && <p>{w.teamAsk}</p>}
            {panel === "remove" && <p>{w.removeAsk}</p>}
          </div>
        </Dialog>
      )}
    </div>
  );
}

function Rename({ space, busy, onSave }: { space: Space; busy: boolean; onSave: (title: string, icon: string) => void }) {
  const w = useSpaceWords();
  const [title, setTitle] = useState(space.title);
  const [icon, setIcon] = useState(space.icon);
  return (
    <form onSubmit={(event) => { event.preventDefault(); onSave(title, icon); }}>
      <label>{w.name}<input required maxLength={80} value={title} onChange={(event) => setTitle(event.target.value)} /></label>
      <label>{w.icon}<input required maxLength={8} value={icon} onChange={(event) => setIcon(event.target.value)} /></label>
      <div className="share-app-actions"><button type="submit" className="is-main" disabled={busy || !title.trim() || !icon.trim()}>{w.save}</button></div>
    </form>
  );
}

function Share({ space, apiKey, busy, onSet }: { space: Space; apiKey: string; busy: boolean; onSet: (work: () => Promise<SharedApp>) => void }) {
  const w = useSpaceWords();
  const [copied, setCopied] = useState(false);
  const { app } = space;
  const on = app.status === "on";
  return (
    <>
      {app.status === "blocked" ? <p role="alert">{w.paused}</p> : on ? <input readOnly value={app.url} aria-label={w.copyLink} onFocus={(event) => event.target.select()} /> : <p>{w.linkOff}</p>}
      <p>{w.linkSafe}</p>
      {app.status !== "blocked" && (
        <div className="share-app-actions">
          {on && <button type="button" className="is-main" onClick={() => void copyText(app.url).then(setCopied)}>{copied ? w.copied : w.copyLink}</button>}
          {on && <a href={app.url} target="_blank" rel="noreferrer">{w.openLink}</a>}
          <button type="button" className={on ? undefined : "is-main"} disabled={busy} onClick={() => onSet(() => switchSharedApp(app.id, !on, apiKey))}>{on ? w.linkStop : w.linkOn}</button>
        </div>
      )}
      {on && <label className="app-editor-pick"><input type="checkbox" checked={app.invitedOnly} disabled={busy} onChange={(event) => { const only = event.target.checked; onSet(() => setAppInvitedOnly(app.id, only, apiKey)); }} /> {w.invitedOnly}</label>}
      <AccessPeople kind="app" id={app.id} apiKey={apiKey} />
      {on && <AppAnswers app={app} apiKey={apiKey} whenAsked />}
    </>
  );
}

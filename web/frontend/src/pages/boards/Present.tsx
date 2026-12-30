import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "./Icon";
import { Marks } from "./Marks";
import type { Sheet } from "./exporting";
import type { W } from "./text";

/** The whole screen for one page at a time. Keys, clicks at the sides and swipes turn the pages. */
export function Present({ sheets, notes, start, w, onClose, children }: { sheets: Sheet[]; notes: string[]; start: number; w: W; onClose: (at: number) => void; children?: ReactNode }) {
  const [at, setAt] = useState(start);
  const [side, setSide] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [quiet, setQuiet] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const now = useRef(at);
  const touch = useRef<[number, number] | null>(null);
  const rest = useRef(0);
  const close = useRef(onClose);
  useLayoutEffect(() => { now.current = at; close.current = onClose; });
  const pages = sheets.length;
  const go = useCallback((by: number) => setAt((old) => Math.max(0, Math.min(pages - 1, old + by))), [pages]);
  const wake = () => { setQuiet(false); window.clearTimeout(rest.current); rest.current = window.setTimeout(() => setQuiet(true), 2600); };

  useEffect(() => {
    // iPhone has no full screen for a page. The layer over the page is enough there.
    let full = false;
    void box.current?.requestFullscreen?.().then(() => { full = true; }, () => undefined);
    box.current?.focus();
    wake();
    const clock = window.setInterval(() => setSeconds((old) => old + 1), 1000);
    const change = () => { if (full && !document.fullscreenElement) close.current(now.current); };
    document.addEventListener("fullscreenchange", change);
    return () => {
      window.clearInterval(clock);
      window.clearTimeout(rest.current);
      document.removeEventListener("fullscreenchange", change);
      if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
    };
  }, []);
  useEffect(() => {
    const key = (event: KeyboardEvent) => {
      const by = { ArrowRight: 1, ArrowDown: 1, PageDown: 1, " ": 1, Enter: 1, ArrowLeft: -1, ArrowUp: -1, PageUp: -1, Backspace: -1 }[event.key];
      if ((event.target as HTMLElement).tagName === "BUTTON" && [" ", "Enter"].includes(event.key)) return;
      if (event.key === "Escape") close.current(now.current);
      else if (pages && by) { event.preventDefault(); go(by); }
      else if (pages && event.key === "Home") setAt(0);
      else if (pages && event.key === "End") setAt(pages - 1);
      else if (pages && event.key.toLowerCase() === "n") setSide((old) => !old);
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [go, pages]);

  const sheet = sheets[at];
  const picture = useMemo(() => sheet && <svg viewBox={`${sheet.box.x} ${sheet.box.y} ${sheet.box.w} ${sheet.box.h}`} style={{ background: sheet.paper }}><Marks ops={sheet.ops} /></svg>, [sheet]);
  const time = `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
  return (
    <div
      ref={box} className={`bd-present${quiet ? " is-quiet" : ""}${sheet ? "" : " is-dash"}`} data-board-dialog tabIndex={-1} role="dialog" aria-modal="true" aria-label={w.present} onPointerMove={wake}
      onTouchStart={(event) => { touch.current = [event.touches[0].clientX, event.touches[0].clientY]; wake(); }}
      onTouchEnd={(event) => { const from = touch.current; const [x, y] = [event.changedTouches[0].clientX, event.changedTouches[0].clientY]; if (from && sheets.length && Math.abs(x - from[0]) > 45 && Math.abs(x - from[0]) > Math.abs(y - from[1])) go(x < from[0] ? 1 : -1); touch.current = null; }}
    >
      {sheet ? <div className="bd-stage" style={{ background: sheet.paper }} aria-live="polite" onClick={(event) => { const wide = event.currentTarget.clientWidth; go(event.nativeEvent.offsetX < wide * 0.25 && event.target === event.currentTarget ? -1 : event.clientX < wide * 0.25 ? -1 : 1); }}>{picture}</div> : <div className="bd-stage-dash">{children}</div>}
      {sheet && side && <aside className="bd-speaker"><strong>{at + 1} / {sheets.length} · {w.timer} {time}</strong><p>{notes[at] || w.noNotes}</p></aside>}
      <div className="bd-present-bar">
        {sheet && sheets.length > 1 && <><button type="button" className="bd-icon" onClick={() => go(-1)} disabled={at === 0} aria-label={w.previous}><Icon name="back" /></button><span>{at + 1} / {sheets.length}</span><button type="button" className="bd-icon" onClick={() => go(1)} disabled={at === sheets.length - 1} aria-label={w.next}><Icon name="next" /></button></>}
        {sheet && notes.some(Boolean) && <button type="button" className={`bd-icon${side ? " is-on" : ""}`} onClick={() => setSide(!side)} aria-label={w.showNotes} title={w.showNotes} aria-pressed={side}><Icon name="notes" /></button>}
        <button type="button" className="bd-icon" onClick={() => onClose(at)} aria-label={w.presentEnd} title={w.presentEnd}><Icon name="close" /></button>
      </div>
    </div>
  );
}

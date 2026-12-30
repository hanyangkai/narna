import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import { Icon } from "./Icon";

/** A window over the board. While it is open, the board's own shortcuts rest. */
export function Dialog({ title, onClose, closeLabel, wide, children, foot }: { title: string; onClose: () => void; closeLabel: string; wide?: boolean; children: ReactNode; foot?: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useLayoutEffect(() => { close.current = onClose; });
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    if (!box.current?.contains(document.activeElement)) box.current?.focus();
    const key = (event: KeyboardEvent) => {
      if (event.key === "Escape") close.current();
      if (event.key !== "Tab" || !box.current) return;
      const stops = [...box.current.querySelectorAll<HTMLElement>("button:not(:disabled), input, select, textarea, a[href]")].filter((el) => el.offsetParent);
      const [first, last] = [stops[0], stops[stops.length - 1]];
      if (event.shiftKey && (document.activeElement === first || document.activeElement === box.current)) { event.preventDefault(); last?.focus(); } else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus(); }
    };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); before?.focus?.(); };
  }, []);
  return (
    <div className="bd-shade" data-board-dialog onPointerDown={(event) => event.target === event.currentTarget && onClose()}>
      <div ref={box} className={`bd-dialog${wide ? " is-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}>
        <header><h2>{title}</h2><button type="button" className="bd-icon" onClick={onClose} aria-label={closeLabel}><Icon name="close" /></button></header>
        <div className="bd-dialog-body">{children}</div>
        {foot && <footer>{foot}</footer>}
      </div>
    </div>
  );
}

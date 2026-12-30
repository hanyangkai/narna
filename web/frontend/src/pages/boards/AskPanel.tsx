import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icon";
import { say } from "./boardsApi";
import type { W } from "./text";

/** Talk to NARNA about the open page. Editing waits while it works, so that nothing is lost. */
export function AskPanel({ w, lang, dash, picked, locked, onAsk, onClose }: { w: W; lang: string; dash: boolean; picked: Set<string>; locked: boolean; onAsk: (ask: string) => Promise<string>; onClose: () => void }) {
  const [ask, setAsk] = useState("");
  const [talk, setTalk] = useState<Array<{ who: "me" | "narna" | "problem"; text: string }>>([]);
  const end = useRef<HTMLDivElement>(null);
  const label = picked.size ? w.askPicked : dash ? w.askDash : w.askPage;
  useEffect(() => { void end.current?.scrollIntoView({ block: "nearest" }); }, [talk, locked]);
  const send = async () => {
    const text = ask.trim();
    if (!text || locked) return;
    setAsk("");
    setTalk((old) => [...old, { who: "me", text }]);
    try {
      const said = await onAsk(text);
      setTalk((old) => [...old, { who: "narna", text: said || w.done }]);
    } catch (problem) {
      setTalk((old) => [...old, { who: "problem", text: say(problem, lang) }]);
      setAsk(text);
    }
  };
  return (
    <aside className="bd-ask" aria-label={w.narna}>
      <header><h2>{w.narna}</h2><button type="button" className="bd-icon" onClick={onClose} aria-label={w.close}><Icon name="close" /></button></header>
      <div className="bd-talk" aria-live="polite">
        {!talk.length && <p className="bd-quiet">{w.askHint}</p>}
        {talk.map((row, n) => <p key={n} className={`is-${row.who}`}>{row.text}</p>)}
        {locked && <p className="bd-quiet">{w.thinking}</p>}
        <div ref={end} />
      </div>
      <form onSubmit={(event) => { event.preventDefault(); void send(); }}>
        <textarea rows={3} value={ask} maxLength={4000} aria-label={label} placeholder={label} disabled={locked} onChange={(event) => setAsk(event.target.value)} onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(); } }} />
        <button type="submit" className="bd-button is-main" disabled={locked || !ask.trim()}>{w.send}</button>
      </form>
    </aside>
  );
}

import { useState } from "react";
import { Link } from "react-router-dom";
import type { Space } from "./spacesApi";
import { useSpaceWords } from "./text";
import "./spaces.css";

/** Every page the person has inside NARNA, and the place to ask for a new one. */
export function SpacesHome({ spaces, failed, onRetry, onAsk }: { spaces: Space[] | null; failed: boolean; onRetry: () => void; onAsk: (request: string) => void }) {
  const w = useSpaceWords();
  const [need, setNeed] = useState("");
  const ideas = [[w.idea1, w.idea1Ask], [w.idea2, w.idea2Ask], [w.idea3, w.idea3Ask], [w.idea4, w.idea4Ask], [w.idea5, w.idea5Ask]];
  return (
    <div className="app-panel">
      <div className="app-panel-inner sp-home">
        <h1>{w.title}</h1>
        <p className="app-muted">{w.lead}</p>
        <form onSubmit={(event) => { event.preventDefault(); if (need.trim()) onAsk(w.ask + need.trim()); }}>
          <label htmlFor="sp-need">{w.need}</label>
          <textarea id="sp-need" rows={2} maxLength={1500} value={need} placeholder={w.hint} onChange={(event) => setNeed(event.target.value)} />
          <button type="submit" className="app-card-action app-card-action-primary" disabled={!need.trim()}>{w.make}</button>
        </form>
        <p className="app-muted">{w.ideas}</p>
        <div className="sp-ideas">{ideas.map(([name, ask]) => <button key={name} type="button" className="app-card-action" onClick={() => onAsk(ask)}>{name}</button>)}</div>
        <h2>{w.mine}</h2>
        {failed ? <p role="alert">{w.failed} <button type="button" className="app-card-action" onClick={onRetry}>{w.retry}</button></p>
          : !spaces ? <p className="app-muted">{w.loading}</p>
            : !spaces.length ? <p className="app-muted">{w.none}</p> : (
              <ul className="sp-list">
                {spaces.map((space) => (
                  <li key={space.id}><Link to={`/spaces/${space.id}`}>
                    <span className="sp-icon" aria-hidden="true">{space.icon}</span>
                    <span><strong>{space.title}</strong><small>{space.outside ? w.outside : !space.mine ? w.byTeam : space.team ? w.team : w.private} · {new Date(space.updatedAt).toLocaleDateString()}</small></span>
                  </Link></li>
                ))}
              </ul>
            )}
      </div>
    </div>
  );
}

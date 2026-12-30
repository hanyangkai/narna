import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { makeSpace, type SpaceRef } from "./spacesApi";
import { useSpaceWords } from "./text";
import "./spaces.css";

/** Under the answer that made or changed a page. */
export function SpaceCard({ space, problem }: { space?: SpaceRef; problem?: string }) {
  const w = useSpaceWords();
  if (problem) return <p className="sp-problem" role="alert">{({ large: w.problem_large, password: w.problem_password, full: w.problem_full } as Record<string, string>)[problem] || w.problem_other}</p>;
  if (!space) return null;
  return (
    <Link className="sp-card" to={`/spaces/${space.id}`}>
      <span className="sp-icon" aria-hidden="true">{space.icon}</span>
      <span><strong>{space.title}</strong><small>{w.openHereLead}</small></span>
      <b>{w.openHere}</b>
    </Link>
  );
}

/** For a web page that the answer made as a file: use it inside NARNA instead of by a link. */
export function KeepHere({ artifactId, apiKey }: { artifactId: string; apiKey: string }) {
  const w = useSpaceWords();
  const go = useNavigate();
  const [state, setState] = useState<"" | "busy" | "failed" | "full">("");
  const keep = async () => {
    setState("busy");
    try {
      go(`/spaces/${(await makeSpace({ artifactId }, apiKey)).id}`);
    } catch (error) {
      setState(error instanceof Error && error.message.includes("apps for one account") ? "full" : "failed");
    }
  };
  return (
    <button type="button" className="ask-artifact-card" disabled={state === "busy"} onClick={() => void keep()}>
      <strong>{w.keepHere}</strong><span>{state === "failed" ? w.failedAction : state === "full" ? w.full50 : state === "busy" ? w.loading : w.keepHereLead}</span>
    </button>
  );
}

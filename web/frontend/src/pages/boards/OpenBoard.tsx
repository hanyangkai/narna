import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { MadeFile } from "../../api";
import { makeBoard, say } from "./boardsApi";
import { useWords } from "./text";

/** On a file in the chat: opens a copy of it that can be edited in the browser. */
export function OpenBoard({ file }: { file: MadeFile }) {
  const { w, lang } = useWords();
  const go = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const kind = file.format === "pptx" ? "slides" : "dashboard";
  const open = async () => {
    setBusy(true);
    setError("");
    try { go(`/boards/${(await makeBoard({ kind, artifactId: file.artifactId, title: file.title })).id}`); } catch (problem) { setError(say(problem, lang)); setBusy(false); }
  };
  return (
    <button type="button" className="ask-artifact-card" disabled={busy} onClick={() => void open()}>
      <strong>{kind === "slides" ? w.openSlides : w.openDash}</strong>
      <span role={error ? "alert" : undefined}>{error || (busy ? w.loading : file.title)}</span>
    </button>
  );
}

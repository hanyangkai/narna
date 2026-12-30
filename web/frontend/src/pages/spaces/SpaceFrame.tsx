import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { appPhoto } from "../../api";
import { Dialog } from "../boards/Dialog";
import { outsideUrl, pageCall, pageFile, screenPath } from "./spacesApi";
import { useSpaceWords } from "./text";
import "../boards/boards.css";

const KEY = "narna-app";
export type Spot = { tag: string; text: string; code: string };

type Props = {
  id: string; title: string; src: string; apiKey: string; picking: boolean;
  /** Goes up by one each time the assistant may have changed the rows. */
  changes: number;
  onTell: (text: string) => void; onGo: (path: string) => void; onPicked: (spot: Spot) => void;
};

function kept(id: string): string {
  try {
    return localStorage.getItem(`narna-space:${id}`) || "{}";
  } catch {
    return "{}";
  }
}

const dataUrl = (blob: Blob) => new Promise<string>((done, failed) => {
  const reader = new FileReader();
  reader.onload = () => done(String(reader.result));
  reader.onerror = () => failed(new Error("this picture cannot be read"));
  reader.readAsDataURL(blob);
});

/**
 * The page itself, in a frame with an origin of its own. Its code was written by the assistant and may show what
 * strangers sent, so it has no sign-in and no network. It asks this component, which does only what is listed here.
 */
export function SpaceFrame({ id, title, src, apiKey, picking, changes, onTell, onGo, onPicked }: Props) {
  const w = useSpaceWords();
  const frame = useRef<HTMLIFrameElement>(null);
  const [link, setLink] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [address] = useState(() => `${src}#${KEY}=${encodeURIComponent(kept(id))}`);
  const act = useRef({ onTell, onGo, onPicked });
  useLayoutEffect(() => { act.current = { onTell, onGo, onPicked }; });

  const send = useCallback((message: Record<string, unknown>) => frame.current?.contentWindow?.postMessage({ [KEY]: 1, ...message }, "*"), []);
  useEffect(() => { send({ type: "pick", on: picking }); }, [picking, send]);
  const seen = useRef(changes);
  useEffect(() => {
    if (seen.current !== changes) send({ type: "changed" });
    seen.current = changes;
  }, [changes, send]);

  useEffect(() => {
    const words = (value: unknown, limit: number) => String(value ?? "").replace(/\s+/g, " ").trim().slice(0, limit);
    const work = async (op: string, name: string, value: unknown) => {
      if (op === "file") { setFile(pageFile(value, name)); return true; }
      if (op === "photoUrl") return dataUrl(await appPhoto(id, String(value), apiKey));
      return pageCall(id, apiKey, op, name, value);
    };
    const heard = (event: MessageEvent) => {
      const data = event.data as Record<string, unknown> | null;
      if (!frame.current || event.source !== frame.current.contentWindow || data?.[KEY] !== 1) return;
      if (data.type === "save") {
        try {
          const text = JSON.stringify(data.data);
          if (text && text.length <= 200_000) localStorage.setItem(`narna-space:${id}`, text);
        } catch {
          // The page works without it. Only its own small settings are lost.
        }
      } else if (data.type === "data") {
        work(String(data.op), String(data.name), data.value).then(
          (value) => send({ type: "answer", id: data.id, value }),
          (error) => send({ type: "answer", id: data.id, error: words(error instanceof Error ? error.message : "failed", 200) }),
        );
      } else if (data.type === "tell") act.current.onTell(String(data.text ?? "").trim().slice(0, 2000));
      else if (data.type === "go") { const path = screenPath(data.path); if (path) act.current.onGo(path); }
      else if (data.type === "open") { const url = outsideUrl(data.url); if (url) setLink(url); }
      else if (data.type === "picked") act.current.onPicked({ tag: words(data.tag, 20), text: words(data.text, 120), code: words(data.code, 300) });
    };
    window.addEventListener("message", heard);
    return () => window.removeEventListener("message", heard);
  }, [id, apiKey, send]);

  const saveFile = () => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = file.name;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    setFile(null);
  };
  return (
    <>
      <iframe ref={frame} className="sp-frame" title={title} src={address} sandbox="allow-scripts allow-forms allow-modals" referrerPolicy="no-referrer" onLoad={() => send({ type: "pick", on: picking })} />
      {link && <Dialog title={w.leave} closeLabel={w.close} onClose={() => setLink("")} foot={<a className="bd-button is-main" href={link} target="_blank" rel="noopener noreferrer" onClick={() => setLink("")}>{w.go}</a>}><p className="sp-url">{link}</p></Dialog>}
      {file && <Dialog title={w.saveFile} closeLabel={w.close} onClose={() => setFile(null)} foot={<button type="button" className="bd-button is-main" onClick={saveFile}>{w.save}</button>}><p className="sp-url">{file.name}</p></Dialog>}
    </>
  );
}

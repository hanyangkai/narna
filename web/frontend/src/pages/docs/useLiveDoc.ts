import { useCallback, useEffect, useRef, useState } from "react";
import { usePolling } from "../../hooks/usePolling";
import { canEdit, checkDoc, DocError, type LiveDoc, type OpenDoc, saveDoc } from "./docsApi";

export type SaveState = "saved" | "unsaved" | "saving" | "offline" | "tooLarge" | "gone";
type Editor = {
  /** The content on the screen, in the saved form. */
  read: () => string;
  /** Put another state on the screen. */
  apply: (content: string) => void;
  merge: (base: string, mine: string, theirs: string) => { content: string; clash: boolean };
};
type Draft = { base: string; content: string };

const WAIT = 1500;
const draftKey = (id: string) => `narna_doc_draft_${id}`;

function readDraft(id: string): Draft | null {
  try {
    const draft = JSON.parse(localStorage.getItem(draftKey(id)) || "null") as Draft | null;
    return draft && typeof draft.base === "string" && typeof draft.content === "string" ? draft : null;
  } catch {
    return null;
  }
}

/** Saves while the person types, takes in what others saved, and keeps unsaved work on the device when the connection is gone. */
export function useLiveDoc(doc: OpenDoc, apiKey: string, editor: Editor, onTitle: (title: string) => void) {
  const [state, setState] = useState<SaveState>("saved");
  const [clash, setClash] = useState(false);
  const live = useRef({ rev: doc.rev, base: doc.content, dirty: false, busy: null as Promise<void> | null, timer: 0, keep: undefined as "ask" | "conflict" | undefined, over: false });
  const screen = useRef(editor);
  screen.current = editor;

  const plan = useCallback((delay: number) => {
    window.clearTimeout(live.current.timer);
    live.current.timer = window.setTimeout(() => void flush.current(), delay);
  }, []);

  const incoming = useCallback((theirs: OpenDoc | (LiveDoc & { content: string })) => {
    const now = live.current;
    if (now.dirty) {
      const joined = screen.current.merge(now.base, screen.current.read(), theirs.content);
      if (joined.clash) {
        now.keep = "conflict"; // the server keeps their state as a version before mine goes over it
        setClash(true);
      }
      screen.current.apply(joined.content);
    } else screen.current.apply(theirs.content);
    now.base = theirs.content;
    now.rev = theirs.rev;
  }, []);

  const save = useCallback(async (): Promise<void> => {
    const now = live.current;
    window.clearTimeout(now.timer);
    if (now.busy) {
      await now.busy;
      return now.dirty ? save() : undefined;
    }
    if (!now.dirty || now.over) return;
    const run = async () => {
      setState("saving");
      for (let tries = 0; tries < 4; tries += 1) {
        const content = screen.current.read();
        const keep = now.keep;
        now.dirty = false;
        try {
          const saved = await saveDoc(apiKey, doc.id, { content, rev: now.rev, keep });
          now.rev = saved.rev;
          now.base = content;
          if (now.keep === keep) now.keep = undefined;
          localStorage.removeItem(draftKey(doc.id));
          setState(now.dirty ? "unsaved" : "saved");
          if (now.dirty) plan(WAIT);
          return;
        } catch (error) {
          now.dirty = true;
          if (error instanceof DocError && error.status === 409 && error.doc) {
            incoming(error.doc);
            continue;
          }
          if (error instanceof DocError && (error.status === 403 || error.status === 404 || error.status === 409)) {
            now.over = true;
            setState("gone");
            return;
          }
          try {
            localStorage.setItem(draftKey(doc.id), JSON.stringify({ base: now.base, content }));
          } catch {
            /* the device has no room: the page still holds it */
          }
          const large = error instanceof DocError && (error.status === 413 || error.status === 400);
          setState(large ? "tooLarge" : "offline");
          if (!large) plan(6000);
          return;
        }
      }
      plan(WAIT);
    };
    now.busy = run().finally(() => {
      now.busy = null;
    });
    return now.busy;
  }, [apiKey, doc.id, incoming, plan]);
  const flush = useRef(save);
  flush.current = save;

  const touch = useCallback(() => {
    if (live.current.over) return;
    live.current.dirty = true;
    setState((value) => (value === "saving" || value === "offline" ? value : "unsaved"));
    plan(WAIT);
  }, [plan]);

  /** Save what is there, change the content, and have the server keep the state from before. */
  const changeByNarna = useCallback(async (change: () => void) => {
    await flush.current();
    live.current.keep = "ask";
    change();
    live.current.dirty = true;
    await flush.current();
  }, []);

  /** The content was replaced on the server, for example by an older version. */
  const replaced = useCallback((next: OpenDoc) => {
    live.current.dirty = false;
    incoming(next);
    setState("saved");
  }, [incoming]);

  usePolling(async () => {
    const now = live.current;
    if (now.busy || now.over) return;
    const asked = now.rev;
    let latest: LiveDoc;
    try {
      latest = await checkDoc(apiKey, doc.id, asked);
    } catch (error) {
      if (error instanceof DocError && error.status === 404) {
        now.over = true;
        setState("gone");
        return;
      }
      throw error;
    }
    if (latest.trashed) {
      now.over = true;
      setState("gone");
      return;
    }
    onTitle(latest.title);
    if (!now.busy && now.rev === asked && latest.rev > asked && latest.content !== undefined) incoming(latest as OpenDoc);
  }, 5000);

  useEffect(() => {
    const draft = readDraft(doc.id);
    if (draft && draft.content !== doc.content && canEdit(doc)) {
      // Work from an earlier visit that never reached the server.
      const joined = screen.current.merge(draft.base, draft.content, doc.content);
      screen.current.apply(joined.content);
      if (joined.clash) {
        live.current.keep = "conflict";
        setClash(true);
      }
      live.current.dirty = true;
      plan(0);
    }
    const leave = (event: BeforeUnloadEvent) => {
      if (!live.current.dirty && !live.current.busy) return;
      void flush.current();
      event.preventDefault();
    };
    const hide = () => {
      if (document.hidden) void flush.current();
    };
    window.addEventListener("beforeunload", leave);
    document.addEventListener("visibilitychange", hide);
    return () => {
      window.removeEventListener("beforeunload", leave);
      document.removeEventListener("visibilitychange", hide);
      void flush.current();
      window.clearTimeout(live.current.timer);
    };
  }, [doc.id]);

  return { state, clash, dismissClash: () => setClash(false), touch, save, changeByNarna, replaced };
}

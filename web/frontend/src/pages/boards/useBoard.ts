import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { BoardError, newerBoard, picturesOf, readBoard, saveBoard } from "./boardsApi";
import type { Board, Doc, ShopRow, Theme } from "./model";

export type SaveState = "saved" | "saving" | "unsaved" | "conflict" | "too_large";

/** One open board: its content, undo, and saving a moment after each change. */
export function useBoard(id: string) {
  const [board, setBoard] = useState<Board | null>(null);
  const [themes, setThemes] = useState<Record<string, Theme>>({});
  const [shops, setShops] = useState<ShopRow[]>([]);
  const [error, setError] = useState<unknown>(null);
  const [state, setState] = useState<SaveState>("saved");
  const [steps, setSteps] = useState({ undo: 0, redo: 0 });
  const now = useRef<Board | null>(null);
  const kept = useRef<{ doc: Doc; title: string } | null>(null);
  const past = useRef<Doc[]>([]);
  const future = useRef<Doc[]>([]);
  const last = useRef({ key: "", at: 0 });
  const timer = useRef(0);
  const running = useRef<Promise<void> | null>(null);
  const stuck = useRef(false);

  const show = (next: Board) => { now.current = next; setBoard(next); };
  const count = () => setSteps({ undo: past.current.length, redo: future.current.length });

  const load = useCallback(async () => {
    setError(null);
    picturesOf(id);
    try {
      const found = await readBoard(id);
      window.clearTimeout(timer.current);
      kept.current = { doc: found.board.doc, title: found.board.title };
      stuck.current = false;
      past.current = [];
      future.current = [];
      count();
      show(found.board);
      setThemes(found.themes);
      setShops(found.shops);
      setState("saved");
    } catch (problem) {
      setError(problem);
    }
  }, [id]);
  useEffect(() => { void load(); }, [load]);

  const dirty = () => Boolean(now.current && kept.current && (now.current.doc !== kept.current.doc || now.current.title !== kept.current.title));

  const saver = useRef<() => Promise<void>>(async () => undefined);
  const later = useCallback((wait = 900) => { window.clearTimeout(timer.current); timer.current = window.setTimeout(() => void saver.current(), wait); }, []);

  const save = useCallback(async (): Promise<void> => {
    window.clearTimeout(timer.current);
    while (running.current) await running.current;
    if (!dirty() || stuck.current) return;
    const sent = now.current!;
    const base = kept.current!;
    setState("saving");
    running.current = (async () => {
      try {
        const row = await saveBoard(id, { baseVersion: sent.version, ...(sent.doc !== base.doc ? { doc: sent.doc } : {}), ...(sent.title !== base.title ? { title: sent.title } : {}) });
        kept.current = { doc: sent.doc, title: sent.title };
        show({ ...now.current!, version: row.version, updatedAt: row.updatedAt });
        setState(dirty() ? "unsaved" : "saved");
        if (dirty()) later(600);
      } catch (problem) {
        const code = problem instanceof BoardError ? problem.code : "";
        stuck.current = code === "changed_elsewhere";
        setState(code === "changed_elsewhere" ? "conflict" : code === "too_large" ? "too_large" : "unsaved");
        if (!stuck.current && code !== "too_large") later(5000);
      }
    })();
    await running.current;
    running.current = null;
  }, [id, later]);
  useLayoutEffect(() => { saver.current = save; }, [save]);

  /** Changes that share a key and follow each other closely are one step to undo. A key with g: is one gesture, however long it takes. */
  const change = useCallback((doc: Doc, key = "") => {
    if (!now.current || doc === now.current.doc) return;
    const at = Date.now();
    if (!(key && key === last.current.key && (key.startsWith("g:") || at - last.current.at < 1200))) {
      past.current = [...past.current.slice(-99), now.current.doc];
    }
    last.current = { key, at };
    future.current = [];
    count();
    show({ ...now.current, doc });
    later();
  }, [later]);

  const step = useCallback((back: boolean) => {
    const [from, to] = back ? [past, future] : [future, past];
    const doc = from.current[from.current.length - 1];
    if (!doc || !now.current) return;
    from.current = from.current.slice(0, -1);
    to.current = [...to.current, now.current.doc];
    last.current = { key: "", at: 0 };
    count();
    show({ ...now.current, doc });
    later();
  }, [later]);

  const rename = useCallback((title: string) => {
    if (!now.current) return;
    show({ ...now.current, title });
    later();
  }, [later]);

  /** Takes a state the server made, such as NARNA's change. Undo leads back from it. */
  const take = useCallback((next: Board) => {
    if (now.current) past.current = [...past.current.slice(-99), now.current.doc];
    future.current = [];
    last.current = { key: "", at: 0 };
    kept.current = { doc: next.doc, title: next.title };
    count();
    show(next);
    setState("saved");
  }, []);

  /** Saves this page's content over the other one, which stays in the history. */
  const keepMine = useCallback(async () => {
    const other = await readBoard(id).catch(() => null);
    if (!other || !now.current) return;
    kept.current = { doc: other.board.doc, title: other.board.title };
    show({ ...now.current, version: other.board.version });
    stuck.current = false;
    await save();
  }, [id, save]);

  // Someone else may be working on it too. Their changes appear here as long as this page has none of its own.
  useEffect(() => {
    const look = async () => {
      const mine = now.current;
      if (!mine || document.visibilityState !== "visible" || running.current || dirty()) return;
      const newer = await newerBoard(id, mine.version).catch(() => null);
      if (!newer || running.current || dirty() || now.current?.version !== mine.version) return;
      kept.current = { doc: newer.doc, title: newer.title };
      past.current = [];
      future.current = [];
      count();
      show(newer);
    };
    const timer = window.setInterval(() => void look(), 15_000);
    window.addEventListener("focus", look);
    return () => { window.clearInterval(timer); window.removeEventListener("focus", look); };
  }, [id]);

  useEffect(() => {
    const leave = (event: BeforeUnloadEvent) => { if (dirty()) { void save(); event.preventDefault(); } };
    const hide = () => { if (document.visibilityState === "hidden") void save(); };
    window.addEventListener("beforeunload", leave);
    document.addEventListener("visibilitychange", hide);
    return () => {
      window.removeEventListener("beforeunload", leave);
      document.removeEventListener("visibilitychange", hide);
      void save();
    };
  }, [save]);

  return { board, themes, shops, error, state, steps, load, save, change, undo: () => step(true), redo: () => step(false), rename, take, keepMine, latest: () => now.current };
}

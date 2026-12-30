import { forwardRef, memo, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, useState, type PointerEvent as Press } from "react";
import { Marks } from "./Marks";
import { addPicture, say } from "./boardsApi";
import { color, fontOf, itemBounds, itemOps, LEADING, paperOf, route, textHeight, wordArea } from "./draw";
import { parseTable } from "./data";
import { boundsOf, copied, hasWords, isBox, moved, newId, NOTE_COLORS, together, union, withGroups, without, WORDS, type Box, type CanvasDoc, type Item, type LineItem, type Page, type ShapeName, type Theme, type WordItem } from "./model";
import type { W } from "./text";

export type Tool = "select" | "hand" | "text" | "note" | "shape" | "line" | "pen" | "mark" | "erase" | "frame";
export type CanvasHandle = { fit: () => void; zoom: (by: number) => void; place: (w: number, h: number) => { x: number; y: number }; edit: (id: string) => void };
type View = { x: number; y: number; z: number };
type Point = [number, number];
type Side = "n" | "s" | "e" | "w" | "nw" | "ne" | "sw" | "se";

const SIDES: Side[] = ["nw", "n", "ne", "e", "se", "s", "sw", "w"];
const COPY = "narna-board:";
let clipboard = "";

const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName));
const inside = (box: Box, [x, y]: Point, room = 0) => x >= box.x - room && x <= box.x + box.w + room && y >= box.y - room && y <= box.y + box.h + room;
const tidy = (value: number) => Math.round(value * 10) / 10;

function away([x, y]: Point, points: Point[]): number {
  let best = Infinity;
  for (let n = 1; n < points.length; n += 1) {
    const [[ax, ay], [bx, by]] = [points[n - 1], points[n]];
    const long = (bx - ax) ** 2 + (by - ay) ** 2;
    const t = long ? Math.max(0, Math.min(1, ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / long)) : 0;
    best = Math.min(best, Math.hypot(x - ax - t * (bx - ax), y - ay - t * (by - ay)));
  }
  return best;
}

const One = memo(function One({ item, a, b, theme, paper, lang, writing }: { item: Item; a?: Item; b?: Item; theme: Theme; paper: string; lang: string; writing: boolean }) {
  const ops = useMemo(() => itemOps(writing ? ({ ...item, text: "" } as Item) : item, theme, paper, (id) => (a?.id === id ? a : b?.id === id ? b : undefined), lang), [item, a, b, theme, paper, lang, writing]);
  return <Marks ops={ops} />;
});

export const Canvas = forwardRef<CanvasHandle, {
  page: Page; doc: CanvasDoc; free: boolean; lang: string; w: W; tool: Tool; setTool: (tool: Tool) => void; shape: ShapeName; locked: boolean;
  picked: Set<string>; setPicked: (ids: Set<string>) => void; onItems: (items: Item[], key?: string) => void; onGrid: (id: string) => void; onError: (text: string) => void;
}>(function Canvas({ page, doc, free, lang, w, tool, setTool, shape, locked, picked, setPicked, onItems, onGrid, onError }, handle) {
  const holder = useRef<HTMLDivElement>(null);
  const [view, setView] = useState<View>({ x: 0, y: 0, z: 1 });
  const [writing, setWriting] = useState<string | null>(null);
  const [band, setBand] = useState<Box | null>(null);
  const [guides, setGuides] = useState<Array<[number, number, number, number]>>([]);
  const [target, setTarget] = useState<string | null>(null);
  const [space, setSpace] = useState(false);
  const own = useRef(true); // the view still follows the size of the window
  const pointers = useRef(new Map<number, Point>());
  const act = useRef<((point: Point, event: Press) => void) | null>(null);
  const finish = useRef<((point: Point) => void) | null>(null);
  const pinch = useRef<{ far: number; mid: Point; view: View } | null>(null);
  const start = useRef<Item[]>([]);
  const lastDown = useRef({ at: 0, id: "", x: 0, y: 0 });

  const items = page.items;
  const live = useRef({ items, picked, view, page });
  useLayoutEffect(() => { live.current = { items, picked, view, page }; });
  const byId = useMemo(() => new Map(items.map((item) => [item.id, item])), [items]);
  const find = useCallback((id: string) => byId.get(id), [byId]);
  const theme = doc.theme;
  const paper = paperOf(page, theme);
  const unit = free ? 1 : Math.min(doc.w, doc.h) / 720;

  // --- The view -----------------------------------------------------------------------------------

  const fit = useCallback(() => {
    const el = holder.current;
    if (!el?.clientWidth) return;
    const all = free && live.current.items.length ? union(live.current.items.map((item) => itemBounds(item, (id) => live.current.items.find((row) => row.id === id)))) : { x: 0, y: 0, w: doc.w, h: doc.h };
    const edge = el.clientWidth < 700 ? 14 : free ? 90 : 44;
    const dock = 52; // the tools lie over the lower edge
    const z = Math.max(0.05, Math.min((el.clientWidth - 2 * edge) / Math.max(1, all.w), (el.clientHeight - 2 * edge - dock) / Math.max(1, all.h), free ? 1.2 : 3));
    own.current = true;
    setView({ z, x: (el.clientWidth - all.w * z) / 2 - all.x * z, y: (el.clientHeight - dock - all.h * z) / 2 - all.y * z });
  }, [doc.w, doc.h, free]);

  useLayoutEffect(() => {
    fit();
    const watch = new ResizeObserver(() => { if (own.current) fit(); });
    watch.observe(holder.current!);
    return () => watch.disconnect();
  }, [fit, page.id]);

  const zoomAt = useCallback((by: number, x: number, y: number) => {
    own.current = false;
    setView((old) => {
      const z = Math.max(0.05, Math.min(8, old.z * by));
      return { z, x: x - ((x - old.x) * z) / old.z, y: y - ((y - old.y) * z) / old.z };
    });
  }, []);

  useEffect(() => {
    const el = holder.current!;
    const wheel = (event: WheelEvent) => {
      event.preventDefault();
      const box = el.getBoundingClientRect();
      const lines = event.deltaMode === 1 ? 18 : 1;
      if (event.ctrlKey || event.metaKey) zoomAt(Math.exp(-event.deltaY * lines * 0.006), event.clientX - box.left, event.clientY - box.top);
      else {
        own.current = false;
        const [dx, dy] = event.shiftKey && !event.deltaX ? [event.deltaY, 0] : [event.deltaX, event.deltaY];
        setView((old) => ({ ...old, x: old.x - dx * lines, y: old.y - dy * lines }));
      }
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [zoomAt]);

  const middle = (): Point => {
    const el = holder.current!;
    const { x, y, z } = live.current.view;
    return [(el.clientWidth / 2 - x) / z, (el.clientHeight / 2 - y) / z];
  };
  const place = (wide: number, tall: number) => {
    const [x, y] = middle();
    const n = (live.current.items.length % 6) * 14;
    return { x: tidy(x - wide / 2 + n), y: tidy(y - tall / 2 + n) };
  };
  useImperativeHandle(handle, () => ({
    fit, place, edit: (id) => setWriting(id),
    zoom: (by) => zoomAt(by, holder.current!.clientWidth / 2, holder.current!.clientHeight / 2),
  }));

  // --- What is under the pointer ------------------------------------------------------------------

  const hit = (point: Point, only?: (item: Item) => boolean): Item | undefined => {
    const near = 7 / live.current.view.z;
    const all = live.current.items;
    let frame: Item | undefined;
    for (let n = all.length - 1; n >= 0; n -= 1) {
      const item = all[n];
      if (only && !only(item)) continue;
      if (item.type === "line") {
        if (away(point, route(item, find)) <= near + item.width / 2) return item;
      } else if (item.type === "pen") {
        const points = Array.from({ length: item.points.length / 2 }, (_, k): Point => [item.points[2 * k], item.points[2 * k + 1]]);
        if (away(point, points) <= near + item.width / 2) return item;
      } else if (item.type === "frame") {
        if (!frame && inside(itemBounds(item, find), point)) frame = item;
      } else if (inside(item, point)) return item;
    }
    return frame;
  };

  const local = (event: { clientX: number; clientY: number }): Point => {
    const box = holder.current!.getBoundingClientRect();
    return [event.clientX - box.left, event.clientY - box.top];
  };
  const onBoard = ([x, y]: Point): Point => [(x - live.current.view.x) / live.current.view.z, (y - live.current.view.y) / live.current.view.z];

  // --- Snapping -----------------------------------------------------------------------------------

  const snapLines = (skip: Set<string>) => {
    const { view: v } = live.current;
    const el = holder.current!;
    const seen = { x: -v.x / v.z, y: -v.y / v.z, w: el.clientWidth / v.z, h: el.clientHeight / v.z };
    const boxes = start.current.filter((item) => isBox(item) && !skip.has(item.id)).map((item) => boundsOf(item)).filter((box) => box.x < seen.x + seen.w && box.x + box.w > seen.x && box.y < seen.y + seen.h && box.y + box.h > seen.y).slice(0, 200);
    if (!free) boxes.push({ x: 0, y: 0, w: doc.w, h: doc.h });
    return { xs: boxes.flatMap((box) => [box.x, box.x + box.w / 2, box.x + box.w].map((at) => [at, box] as const)), ys: boxes.flatMap((box) => [box.y, box.y + box.h / 2, box.y + box.h].map((at) => [at, box] as const)) };
  };
  type Lines = ReturnType<typeof snapLines>;
  const closest = (places: number[], lines: Lines["xs"]) => {
    let best: { by: number; at: number; box: Box } | null = null;
    for (const at of places) for (const [line, box] of lines) if (Math.abs(line - at) < Math.abs(best?.by ?? 6 / live.current.view.z)) best = { by: line - at, at: line, box };
    return best;
  };
  const guide = (box: Box, x: ReturnType<typeof closest>, y: ReturnType<typeof closest>) => setGuides([
    ...(x ? [[x.at, Math.min(box.y, x.box.y), x.at, Math.max(box.y + box.h, x.box.y + x.box.h)] as [number, number, number, number]] : []),
    ...(y ? [[Math.min(box.x, y.box.x), y.at, Math.max(box.x + box.w, y.box.x + y.box.w), y.at] as [number, number, number, number]] : []),
  ]);

  // --- Gestures -----------------------------------------------------------------------------------

  const begin = () => { start.current = live.current.items; return `g:${newId()}`; };

  const pan = (from: Point) => {
    const first = live.current.view;
    own.current = false;
    act.current = (_point, event) => { const [x, y] = local(event); setView({ ...first, x: first.x + x - from[0], y: first.y + y - from[1] }); };
  };

  const drag = (from: Point, ids: Set<string>) => {
    const key = begin();
    const going = new Set([...together(start.current, ids)].filter((id) => !start.current.find((item) => item.id === id)?.lock));
    if (!going.size) return;
    const box = union(start.current.filter((item) => going.has(item.id)).map((item) => itemBounds(item, find)));
    const lines = snapLines(going);
    let far = false;
    act.current = ([x, y], event) => {
      let [dx, dy] = [x - from[0], y - from[1]];
      if (!far && Math.hypot(dx, dy) * live.current.view.z < 4) return;
      far = true;
      if (event.shiftKey) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
      if (!event.altKey) {
        const [sx, sy] = [closest([box.x + dx, box.x + dx + box.w / 2, box.x + dx + box.w], lines.xs), closest([box.y + dy, box.y + dy + box.h / 2, box.y + dy + box.h], lines.ys)];
        dx += sx?.by || 0;
        dy += sy?.by || 0;
        guide({ ...box, x: box.x + dx, y: box.y + dy }, sx, sy);
      }
      onItems(start.current.map((item) => (going.has(item.id) ? moved(item, tidy(dx), tidy(dy)) : item)), key);
    };
  };

  const resize = (item: Item, side: Side) => {
    if (!isBox(item)) return;
    const key = begin();
    const lines = snapLines(new Set([item.id]));
    act.current = ([px, py], event) => {
      let [x1, y1, x2, y2] = [item.x, item.y, item.x + item.w, item.y + item.h];
      const least = 12;
      const sx = side.includes("e") || side.includes("w") ? closest([px], lines.xs) : null;
      const sy = side.includes("n") || side.includes("s") ? closest([py], lines.ys) : null;
      const [x, y] = [px + (sx?.by || 0), py + (sy?.by || 0)];
      if (side.includes("e")) x2 = Math.max(x1 + least, x);
      if (side.includes("w")) x1 = Math.min(x2 - least, x);
      if (side.includes("s")) y2 = Math.max(y1 + least, y);
      if (side.includes("n")) y1 = Math.min(y2 - least, y);
      const ratio = side.length === 2 && (item.type === "image") !== event.shiftKey;
      if (ratio) {
        const by = Math.max((x2 - x1) / item.w, (y2 - y1) / item.h);
        if (side.includes("w")) x1 = x2 - item.w * by; else x2 = x1 + item.w * by;
        if (side.includes("n")) y1 = y2 - item.h * by; else y2 = y1 + item.h * by;
      } else guide({ x: x1, y: y1, w: x2 - x1, h: y2 - y1 }, sx, sy);
      let next = { ...item, x: tidy(x1), y: tidy(y1), w: tidy(x2 - x1), h: tidy(y2 - y1) } as Item;
      if (next.type === "text") next = { ...next, h: Math.max(next.h, tidy(textHeight(next.text || " ", next.size, next.w, next.bold, next.italic))) };
      onItems(start.current.map((row) => (row.id === item.id ? next : row)), key);
    };
  };

  /** Drags one end of a line. Over an item, the end joins it. */
  const pull = (line: LineItem, end: "from" | "to", fresh: boolean) => {
    const key = begin();
    if (fresh) start.current = [...start.current, line];
    const other = end === "from" ? line.to : line.from;
    let done = line;
    act.current = ([x, y], event) => {
      const over = event.altKey ? undefined : hit([x, y], (item) => isBox(item) && item.type !== "frame" && item.id !== other);
      setTarget(over?.id || null);
      done = end === "from" ? { ...line, x1: tidy(x), y1: tidy(y), from: over?.id } : { ...line, x2: tidy(x), y2: tidy(y), to: over?.id };
      onItems(start.current.map((item) => (item.id === line.id ? done : item)), key);
    };
    finish.current = () => {
      setTarget(null);
      if (fresh && !done.to && !done.from && Math.hypot(done.x2 - done.x1, done.y2 - done.y1) < 8) onItems(start.current.filter((item) => item.id !== line.id), key);
      else setPicked(new Set([line.id]));
    };
  };

  const newLine = (from: Point, id?: string): LineItem => ({ id: newId(), type: "line", x1: tidy(from[0]), y1: tidy(from[1]), x2: tidy(from[0]), y2: tidy(from[1]), from: id, color: "$muted", width: 2.5 * unit, dash: false, head: "end", text: "" });

  const draw = (from: Point, mark: boolean) => {
    const key = begin();
    const points = [tidy(from[0]), tidy(from[1])];
    const id = newId();
    act.current = ([x, y]) => {
      const n = points.length;
      if (n > 3900 || Math.hypot(x - points[n - 2], y - points[n - 1]) * live.current.view.z < 2.5) return;
      points.push(tidy(x), tidy(y));
      onItems([...start.current, { id, type: "pen", points: [...points], color: mark ? "#f2a600" : "$ink", width: (mark ? 18 : 3.5) * unit, mark }], key);
    };
  };

  const rub = (from: Point) => {
    const key = begin();
    const wipe = (point: Point) => {
      const found = hit(point, (item) => item.type === "pen" && !item.lock);
      if (found) onItems(live.current.items.filter((item) => item.id !== found.id), key);
    };
    wipe(from);
    act.current = wipe;
  };

  const create = (from: Point) => {
    const key = begin();
    const id = newId();
    const base = { id, ...WORDS };
    const size = tool === "text" ? [360 * unit, 40 * unit] : tool === "note" ? [176, 132] : tool === "frame" ? [560, 380] : [200 * unit, 110 * unit];
    const build = (box: Box): Item => {
      if (tool === "text") return { ...base, type: "text", ...box, size: (free ? 22 : 28) * unit };
      if (tool === "note") return { ...base, type: "note", ...box, size: 17, color: "#2a2512", fill: NOTE_COLORS[0] };
      if (tool === "frame") return { id, type: "frame", ...box, text: w.frame, fill: "$soft" };
      return { ...base, type: "shape", shape, ...box, size: 20 * unit, align: "center", valign: "middle", fill: "$soft", stroke: "$line", width: 1.5 };
    };
    const put = (box: Box) => {
      const item = build(box);
      // A new section goes behind what it holds.
      onItems(tool === "frame" ? [item, ...start.current] : [...start.current, item], key);
    };
    let sized = false;
    act.current = ([x, y]) => {
      const box = { x: tidy(Math.min(x, from[0])), y: tidy(Math.min(y, from[1])), w: tidy(Math.abs(x - from[0])), h: tidy(Math.abs(y - from[1])) };
      if (Math.max(box.w, box.h) * live.current.view.z < 14) return;
      sized = true;
      put({ ...box, w: Math.max(20, box.w), h: Math.max(20, box.h) });
    };
    finish.current = () => {
      if (!sized) put(tool === "text" ? { x: tidy(from[0]), y: tidy(from[1] - size[1] / 2), w: size[0], h: size[1] } : { x: tidy(from[0] - size[0] / 2), y: tidy(from[1] - size[1] / 2), w: size[0], h: size[1] });
      setPicked(new Set([id]));
      setTool("select");
      if (tool !== "frame") setWriting(id);
    };
  };

  const choose = (from: Point, event: Press) => {
    const found = hit(from);
    const more = event.shiftKey || event.metaKey || event.ctrlKey;
    const again = Date.now() - lastDown.current.at < 400 && Math.hypot(event.clientX - lastDown.current.x, event.clientY - lastDown.current.y) < 12;
    lastDown.current = { at: again ? 0 : Date.now(), id: found?.id || "", x: event.clientX, y: event.clientY };
    if (found && again && !found.lock) {
      setPicked(new Set([found.id]));
      if (found.type === "table" || found.type === "chart") onGrid(found.id);
      else if (hasWords(found)) finish.current = () => setWriting(found.id);
      return;
    }
    if (!found && again && free && event.pointerType === "mouse") {
      const id = newId();
      onItems([...live.current.items, { id, type: "note", ...WORDS, x: tidy(from[0] - 88), y: tidy(from[1] - 66), w: 176, h: 132, size: 17, color: "#2a2512", fill: NOTE_COLORS[0] }]);
      setPicked(new Set([id]));
      finish.current = () => setWriting(id);
      return;
    }
    if (!found) {
      if (event.pointerType === "touch") {
        pan(local(event));
        finish.current = () => { if (!more) setPicked(new Set()); };
        return;
      }
      const before = more ? new Set(picked) : new Set<string>();
      setPicked(before);
      act.current = ([x, y]) => {
        const box = { x: Math.min(x, from[0]), y: Math.min(y, from[1]), w: Math.abs(x - from[0]), h: Math.abs(y - from[1]) };
        setBand(box);
        const caught = live.current.items.filter((item) => {
          const at = itemBounds(item, find);
          return !item.lock && (item.type === "frame" ? at.x >= box.x && at.y >= box.y && at.x + at.w <= box.x + box.w && at.y + at.h <= box.y + box.h : at.x <= box.x + box.w && at.x + at.w >= box.x && at.y <= box.y + box.h && at.y + at.h >= box.y);
        });
        setPicked(withGroups(live.current.items, new Set([...before, ...caught.map((item) => item.id)])));
      };
      finish.current = () => setBand(null);
      return;
    }
    const set = withGroups(live.current.items, new Set([found.id]));
    if (more) {
      const next = new Set(picked);
      const off = picked.has(found.id);
      set.forEach((id) => (off ? next.delete(id) : next.add(id)));
      setPicked(next);
      if (!off) drag(from, next);
      return;
    }
    const chosen = picked.has(found.id) ? picked : set;
    if (chosen !== picked) setPicked(chosen);
    drag(from, chosen);
    if (chosen.size > set.size) finish.current = () => { if (start.current === live.current.items) setPicked(set); };
  };

  const down = (event: Press) => {
    if (event.button === 2) return;
    if (writing) { (document.activeElement as HTMLElement | null)?.blur(); setWriting(null); }
    (document.activeElement as HTMLElement | null)?.blur?.();
    const at = local(event);
    pointers.current.set(event.pointerId, at);
    holder.current!.setPointerCapture(event.pointerId);
    if (pointers.current.size === 2) {
      // A second finger turns whatever began into a zoom, and takes it back.
      if (act.current && start.current.length && start.current !== live.current.items && !["pen", "mark"].includes(tool)) onItems(start.current, "pinch");
      const [a, b] = [...pointers.current.values()];
      act.current = finish.current = null;
      setBand(null);
      pinch.current = { far: Math.hypot(a[0] - b[0], a[1] - b[1]), mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2], view: live.current.view };
      return;
    }
    if (pointers.current.size > 2) return;
    act.current = finish.current = null;
    start.current = live.current.items;
    const from = onBoard(at);
    if (event.button === 1 || space || tool === "hand" || locked) { pan(at); return; }
    const grip = (event.target as Element).closest?.("[data-grip]")?.getAttribute("data-grip");
    const one = picked.size === 1 ? find([...picked][0]) : undefined;
    if (grip && one) {
      if (grip === "from" || grip === "to") pull(one as LineItem, grip, false);
      else if (grip === "join") pull(newLine(from, one.id), "to", true);
      else resize(one, grip as Side);
      return;
    }
    if (tool === "select") choose(from, event);
    else if (tool === "line") pull(newLine(from, hit(from, (item) => isBox(item) && item.type !== "frame")?.id), "to", true);
    else if (tool === "pen" || tool === "mark") draw(from, tool === "mark");
    else if (tool === "erase") rub(from);
    else create(from);
  };

  const move = (event: Press) => {
    if (!pointers.current.has(event.pointerId)) return;
    const at = local(event);
    pointers.current.set(event.pointerId, at);
    if (pinch.current && pointers.current.size >= 2) {
      const [a, b] = [...pointers.current.values()];
      const { far, mid, view: first } = pinch.current;
      const z = Math.max(0.05, Math.min(8, (first.z * Math.hypot(a[0] - b[0], a[1] - b[1])) / (far || 1)));
      const [x, y] = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
      own.current = false;
      setView({ z, x: x - ((mid[0] - first.x) * z) / first.z, y: y - ((mid[1] - first.y) * z) / first.z });
      return;
    }
    act.current?.(onBoard(at), event);
  };

  const up = (event: Press) => {
    if (!pointers.current.delete(event.pointerId)) return;
    if (pinch.current) { if (!pointers.current.size) pinch.current = null; return; }
    const end = finish.current;
    act.current = finish.current = null;
    setGuides([]);
    end?.(onBoard(local(event)));
    if (end && tool === "line") setTool("select");
  };

  // --- Keyboard and clipboard ---------------------------------------------------------------------

  const ends = (line: LineItem) => route(line, find);
  const removePicked = () => {
    const ids = new Set([...picked].filter((id) => !find(id)?.lock));
    if (!ids.size) return;
    onItems(without(items, ids, ends));
    setPicked(new Set());
  };
  const addFiles = async (files: File[], at: Point) => {
    for (const file of files.filter((row) => row.type.startsWith("image/")).slice(0, 10)) {
      try {
        const made = await addPicture(file);
        const wide = Math.min(420 * unit, made.w);
        const item: Item = { id: newId(), type: "image", x: tidy(at[0] - wide / 2), y: tidy(at[1] - (wide * made.h) / made.w / 2), w: tidy(wide), h: tidy((wide * made.h) / made.w), image: made.id, fit: "cover", alt: "", radius: 0 };
        onItems([...live.current.items, item]);
        setPicked(new Set([item.id]));
        at = [at[0] + 24, at[1] + 24];
      } catch (problem) { onError(say(problem, lang)); }
    }
  };

  const keys = useRef<(event: KeyboardEvent) => void>(() => undefined);
  useLayoutEffect(() => {
    keys.current = (event) => {
      if (typing(event.target) || document.querySelector("[data-board-dialog]")) return;
      if (event.key === " ") { event.preventDefault(); setSpace(true); return; }
      if (locked) return;
      const cmd = event.metaKey || event.ctrlKey;
      const key = event.key.toLowerCase();
      const chosen = items.filter((item) => picked.has(item.id));
      const stop = () => event.preventDefault();
      if (key === "delete" || key === "backspace") { stop(); removePicked(); }
      else if (key === "escape") { setPicked(new Set()); setTool("select"); }
      else if (cmd && key === "a") { stop(); setPicked(new Set(items.filter((item) => !item.lock).map((item) => item.id))); }
      else if (cmd && key === "d") { stop(); if (chosen.length) { const more = copied(chosen, 20, 20); onItems([...items, ...more]); setPicked(new Set(more.map((item) => item.id))); } }
      else if (cmd && key === "g") {
        stop();
        const group = event.shiftKey ? undefined : newId("g");
        onItems(items.map((item) => { if (!picked.has(item.id)) return item; const next = { ...item, group }; if (!group) delete next.group; return next; }));
      } else if (cmd && (key === "=" || key === "+")) { stop(); zoomAt(1.2, holder.current!.clientWidth / 2, holder.current!.clientHeight / 2); }
      else if (cmd && key === "-") { stop(); zoomAt(1 / 1.2, holder.current!.clientWidth / 2, holder.current!.clientHeight / 2); }
      else if (cmd && key === "0") { stop(); fit(); }
      else if (cmd) return;
      else if (key.startsWith("arrow") && chosen.length) {
        stop();
        const by = event.shiftKey ? 10 : 1;
        const [dx, dy] = { arrowleft: [-by, 0], arrowright: [by, 0], arrowup: [0, -by], arrowdown: [0, by] }[key] as Point;
        const going = together(items, picked);
        onItems(items.map((item) => (going.has(item.id) && !item.lock ? moved(item, dx, dy) : item)), `nudge${[...picked].join()}`);
      } else if (key === "enter" && chosen.length === 1) {
        stop();
        if (hasWords(chosen[0])) setWriting(chosen[0].id);
        else if (chosen[0].type === "table" || chosen[0].type === "chart") onGrid(chosen[0].id);
      } else {
        const next = ({ v: "select", h: "hand", t: "text", n: "note", r: "shape", l: "line", p: "pen", m: "mark", e: "erase", f: "frame" } as Record<string, Tool>)[key];
        if (next && !event.altKey && (free || !["note", "frame"].includes(next))) setTool(next);
      }
    };
  });
  const clip = useRef<(event: ClipboardEvent) => void>(() => undefined);
  useLayoutEffect(() => {
    clip.current = (event) => {
      if (typing(event.target) || locked || document.querySelector("[data-board-dialog]")) return;
      if (event.type !== "paste") {
        const chosen = items.filter((item) => picked.has(item.id));
        if (!chosen.length || !String(window.getSelection() || "").match(/^$/)) return;
        event.preventDefault();
        clipboard = COPY + JSON.stringify(chosen);
        event.clipboardData?.setData("text/plain", chosen.map((item) => ("text" in item ? item.text : "")).filter(Boolean).join("\n") || " ");
        event.clipboardData?.setData("application/x-narna-board", clipboard);
        if (event.type === "cut") removePicked();
        return;
      }
      const data = event.clipboardData;
      const files = [...(data?.files || [])];
      const given = data?.getData("application/x-narna-board") || "";
      if (given.startsWith(COPY)) {
        event.preventDefault();
        try {
          const more = copied(JSON.parse(given.slice(COPY.length)) as Item[], 24, 24);
          clipboard = COPY + JSON.stringify(more);
          onItems([...items, ...more]);
          setPicked(new Set(more.map((item) => item.id)));
        } catch { /* not ours */ }
        return;
      }
      if (files.some((file) => file.type.startsWith("image/"))) { event.preventDefault(); void addFiles(files, middle()); return; }
      const text = data?.getData("text/plain").trim();
      if (!text) return;
      event.preventDefault();
      const rows = text.includes("\t") ? parseTable(text).slice(0, 40).map((row) => row.slice(0, 12)) : [];
      const wide = (rows.length ? 640 : 480) * unit;
      const size = (free ? 20 : 24) * unit;
      const width = Math.max(0, ...rows.map((row) => row.length));
      const tall = rows.length ? rows.length * 40 * unit : textHeight(text, size, wide);
      const item: Item = rows.length > 1 ? { id: newId(), type: "table", ...place(wide, tall), w: wide, h: tall, rows: rows.map((row) => [...row, ...Array(width - row.length).fill("")]), size: 16 * unit, color: "$ink" } : { id: newId(), type: "text", ...WORDS, ...place(wide, tall), w: wide, h: tidy(tall), text: text.slice(0, 5000), size };
      onItems([...items, item]);
      setPicked(new Set([item.id]));
    };
  });
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => keys.current(event);
    const onUp = (event: KeyboardEvent) => { if (event.key === " ") setSpace(false); };
    const onClip = (event: ClipboardEvent) => clip.current(event);
    window.addEventListener("keydown", onKey);
    window.addEventListener("keyup", onUp);
    for (const name of ["copy", "cut", "paste"] as const) window.addEventListener(name, onClip);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("keyup", onUp);
      for (const name of ["copy", "cut", "paste"] as const) window.removeEventListener(name, onClip);
    };
  }, []);

  // --- Drawing ------------------------------------------------------------------------------------

  const z = view.z;
  const chosen = items.filter((item) => picked.has(item.id));
  const one = chosen.length === 1 && !locked ? chosen[0] : undefined;
  const written = writing ? find(writing) : undefined;
  const px = (value: number) => value / z;
  const grip = (x: number, y: number, name: string, cursor: string, round = false) => (
    <g key={name + x + y} data-grip={name} style={{ cursor }}>
      <circle cx={x} cy={y} r={px(14)} fill="transparent" />
      <rect x={x - px(5)} y={y - px(5)} width={px(10)} height={px(10)} rx={px(round ? 5 : 2)} className="bd-grip" strokeWidth={px(1.5)} />
    </g>
  );

  return (
    <div
      ref={holder} className={`bd-canvas${free ? " is-free" : ""} tool-${space || locked ? "hand" : tool}`} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      onDragOver={(event) => event.preventDefault()} onDrop={(event) => { event.preventDefault(); if (!locked) void addFiles([...event.dataTransfer.files], onBoard(local(event))); }}
      style={free ? { backgroundColor: paper, backgroundImage: `radial-gradient(${theme.line} ${Math.min(1.4, z * 1.4)}px, transparent 0)`, backgroundSize: `${24 * (z < 0.4 ? 4 : 1) * z}px ${24 * (z < 0.4 ? 4 : 1) * z}px`, backgroundPosition: `${view.x}px ${view.y}px` } : undefined}
    >
      <svg className="bd-svg" role="img" aria-label={w.pages}>
        <g transform={`translate(${view.x} ${view.y}) scale(${z})`}>
          {!free && <rect width={doc.w} height={doc.h} fill={paper} className="bd-sheet" />}
          {items.map((item) => <One key={item.id} item={item} a={item.type === "line" && item.from ? find(item.from) : undefined} b={item.type === "line" && item.to ? find(item.to) : undefined} theme={theme} paper={paper} lang={lang} writing={item.id === writing} />)}
          {!free && <rect x={0} y={0} width={doc.w} height={doc.h} className="bd-edge" strokeWidth={px(1)} />}
          <g className="bd-marks">
            {chosen.map((item) => {
              const box = item.type === "line" ? null : boundsOf(item);
              if (!box) return item.type === "line" ? <path key={item.id} d={route(item, find).map(([x, y], n) => `${n ? "L" : "M"}${x} ${y}`).join("")} className="bd-outline" strokeWidth={px(1.5)} /> : null;
              return <rect key={item.id} x={box.x - px(1)} y={box.y - px(1)} width={box.w + px(2)} height={box.h + px(2)} className={`bd-outline${item.lock ? " is-locked" : ""}`} strokeWidth={px(1.5)} />;
            })}
            {target && find(target) && (() => { const box = boundsOf(find(target)!); return <rect x={box.x - px(4)} y={box.y - px(4)} width={box.w + px(8)} height={box.h + px(8)} rx={px(8)} className="bd-target" strokeWidth={px(2.5)} />; })()}
            {guides.map(([x1, y1, x2, y2], n) => <line key={n} x1={x1} y1={y1} x2={x2} y2={y2} className="bd-guide" strokeWidth={px(1)} />)}
            {band && <rect x={band.x} y={band.y} width={band.w} height={band.h} className="bd-band" strokeWidth={px(1)} />}
            {one && !one.lock && !writing && one.type === "line" && (() => {
              const points = route(one, find);
              const last = points[points.length - 1];
              return [grip(points[0][0], points[0][1], "from", "crosshair", true), grip(last[0], last[1], "to", "crosshair", true)];
            })()}
            {one && !one.lock && !writing && isBox(one) && SIDES.filter((side) => side.length === 2 || (one.w * z > 60 && one.h * z > 34) || (one.type === "text" && side === "e")).map((side) => grip(
              side.includes("w") ? one.x : side.includes("e") ? one.x + one.w : one.x + one.w / 2, side.includes("n") ? one.y : side.includes("s") ? one.y + one.h : one.y + one.h / 2, side,
              side === "n" || side === "s" ? "ns-resize" : side === "e" || side === "w" ? "ew-resize" : side === "nw" || side === "se" ? "nwse-resize" : "nesw-resize",
            ))}
            {free && one && !one.lock && !writing && isBox(one) && one.type !== "frame" && ([[one.x + one.w / 2, one.y - px(26)], [one.x + one.w + px(26), one.y + one.h / 2], [one.x + one.w / 2, one.y + one.h + px(26)], [one.x - px(26), one.y + one.h / 2]] as Point[]).map(([x, y]) => (
              <g key={`${x},${y}`} data-grip="join" style={{ cursor: "crosshair" }}><circle cx={x} cy={y} r={px(13)} fill="transparent" /><circle cx={x} cy={y} r={px(5)} className="bd-join" /></g>
            ))}
          </g>
        </g>
      </svg>
      {written && hasWords(written) && (
        <Writer key={written.id} item={written} view={view} theme={theme} hint={w.newText}
          onText={(text) => onItems(live.current.items.map((item) => {
            if (item.id !== written.id || !hasWords(item)) return item;
            const next = { ...item, text };
            return next.type === "text" && next.valign === "top" ? { ...next, h: tidy(Math.max(next.size * LEADING, textHeight(text || " ", next.size, next.w, next.bold, next.italic))) } : next;
          }), `text${written.id}`)}
          onDone={() => {
            setWriting(null);
            const now = live.current.items.find((item) => item.id === written.id);
            if (now?.type === "text" && !now.text.trim()) { onItems(live.current.items.filter((item) => item.id !== now.id), `text${now.id}`); setPicked(new Set()); }
          }} />
      )}
    </div>
  );
});

/** The box to write in, laid exactly over the words that it replaces. */
function Writer({ item, view, theme, hint, onText, onDone }: { item: WordItem; view: View; theme: Theme; hint: string; onText: (text: string) => void; onDone: () => void }) {
  const field = useRef<HTMLTextAreaElement>(null);
  useEffect(() => { field.current?.focus({ preventScroll: true }); field.current?.select(); }, []);
  const { box, pad, size } = wordArea(item);
  const wide = box.w - 2 * pad;
  const tall = Math.max(size * LEADING, textHeight(item.text || " ", size, wide, item.bold, item.italic));
  const top = item.valign === "top" ? box.y + pad : item.valign === "bottom" ? box.y + box.h - pad - tall : box.y + (box.h - tall) / 2;
  return (
    <textarea
      ref={field} className="bd-writer" value={item.text} placeholder={hint} spellCheck={false} onChange={(event) => onText(event.target.value)} onBlur={onDone}
      onPointerDown={(event) => event.stopPropagation()} onKeyDown={(event) => { event.stopPropagation(); if (event.key === "Escape" || (event.key === "Enter" && (event.metaKey || event.ctrlKey))) event.currentTarget.blur(); }}
      style={{
        left: view.x + (box.x + pad) * view.z, top: view.y + top * view.z, width: wide + 2, height: tall + 4, transform: `scale(${view.z})`,
        font: fontOf(size, item.bold, item.italic).replace("px ", `px/${LEADING} `), color: color(item.color, theme), textAlign: item.align,
      }}
    />
  );
}

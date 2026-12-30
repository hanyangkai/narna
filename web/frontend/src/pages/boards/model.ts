/** The content of a board. The server keeps the same fields (web/backend/app/live_boards.py) and drops all others. */

export type Kind = "slides" | "dashboard" | "whiteboard" | "design";
export type Theme = Record<"bg" | "ink" | "muted" | "accent" | "soft" | "on" | "line", string>;
export type Box = { x: number; y: number; w: number; h: number };
export type Words = { text: string; size: number; bold: boolean; italic: boolean; align: "left" | "center" | "right"; valign: "top" | "middle" | "bottom"; color: string };
type Base = { id: string; group?: string; lock?: boolean };

export type ShapeName = "rect" | "round" | "ellipse" | "diamond" | "pill" | "triangle" | "hexagon";
export type ChartType = "bar" | "hbar" | "line" | "area" | "donut";
export type Chart = { type: ChartType; labels: string[]; series: Array<{ name: string; values: Array<number | null> }>; unit: string };

export type TextItem = Base & Box & Words & { type: "text" };
export type ShapeItem = Base & Box & Words & { type: "shape"; shape: ShapeName; fill: string; stroke: string; width: number };
export type NoteItem = Base & Box & Words & { type: "note"; fill: string };
export type FrameItem = Base & Box & { type: "frame"; text: string; fill: string };
export type ImageItem = Base & Box & { type: "image"; image: string; fit: "cover" | "contain"; alt: string; radius: number };
export type TableItem = Base & Box & { type: "table"; rows: string[][]; size: number; color: string };
export type ChartItem = Base & Box & { type: "chart"; chart: Chart; size: number };
export type LineItem = Base & { type: "line"; x1: number; y1: number; x2: number; y2: number; from?: string; to?: string; color: string; width: number; dash: boolean; head: "none" | "end" | "both"; text: string };
export type PenItem = Base & { type: "pen"; points: number[]; color: string; width: number; mark: boolean };
export type BoxItem = TextItem | ShapeItem | NoteItem | FrameItem | ImageItem | TableItem | ChartItem;
export type Item = BoxItem | LineItem | PenItem;
export type WordItem = TextItem | ShapeItem | NoteItem;

export type Page = { id: string; bg: string; notes: string; items: Item[] };
export type Cell = string | number;
export type Source = {
  id: string; title: string; kind: "table" | "shop"; columns?: string[]; rows?: Cell[][]; at?: string;
  figure?: "days" | "channels" | "products" | "totals"; days?: number; shop?: number; lang?: "vi" | "en"; problem?: string; shopName?: string; currency?: string;
};
export type Widget = {
  id: string; type: "kpi" | ChartType | "table" | "text"; title: string; span: number; text?: string; source?: string; label?: string; values?: string[];
  math?: "sum" | "avg" | "count" | "max" | "min" | "last"; unit?: string; top?: number; order?: "given" | "high" | "low"; goal?: number;
};
export type CanvasDoc = { v: 1; theme: Theme; w: number; h: number; pages: Page[] };
export type DashDoc = { v: 1; theme: Theme; sources: Source[]; widgets: Widget[] };
export type Doc = CanvasDoc | DashDoc;
export type BoardRow = { id: string; kind: Kind; title: string; version: number; updatedAt: string };
export type Role = "owner" | "edit" | "comment" | "view";
export type Board = BoardRow & { doc: Doc; role?: Role };
export type SharedRow = BoardRow & { role: Role; from: string };
export type ShopRow = { id: number; name: string; currency: string };

export const NOTE_COLORS = ["#fff0a8", "#ffd9c2", "#ffd3e3", "#cdeed6", "#cfe6fb", "#e2d9fb"];
export const SHAPES: ShapeName[] = ["rect", "round", "ellipse", "diamond", "pill", "triangle", "hexagon"];
export const CHARTS: ChartType[] = ["bar", "hbar", "line", "area", "donut"];
export const DESIGN_SIZES = ["post", "story", "cover", "banner", "poster"] as const;

export const isBox = (item: Item): item is BoxItem => item.type !== "line" && item.type !== "pen";
export const hasWords = (item: Item | undefined): item is WordItem => item?.type === "text" || item?.type === "shape" || item?.type === "note";

export function newId(prefix = "i"): string {
  return `${prefix}_${Array.from(crypto.getRandomValues(new Uint8Array(9)), (n) => (n % 36).toString(36)).join("")}${Date.now().toString(36)}`;
}

export const WORDS: Words = { text: "", size: 24, bold: false, italic: false, align: "left", valign: "top", color: "$ink" };

export function boundsOf(item: Item, line?: Array<[number, number]>): Box {
  if (isBox(item)) return { x: item.x, y: item.y, w: item.w, h: item.h };
  const points: Array<[number, number]> = item.type === "pen"
    ? Array.from({ length: item.points.length / 2 }, (_, n) => [item.points[2 * n], item.points[2 * n + 1]])
    : line || [[item.x1, item.y1], [item.x2, item.y2]];
  const xs = points.map((point) => point[0]);
  const ys = points.map((point) => point[1]);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  return { x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y };
}

export function union(boxes: Box[]): Box {
  if (!boxes.length) return { x: 0, y: 0, w: 0, h: 0 };
  const x = Math.min(...boxes.map((box) => box.x));
  const y = Math.min(...boxes.map((box) => box.y));
  return { x, y, w: Math.max(...boxes.map((box) => box.x + box.w)) - x, h: Math.max(...boxes.map((box) => box.y + box.h)) - y };
}

/** Moves an item. A line that is joined to an item follows that item instead. */
export function moved<T extends Item>(item: T, dx: number, dy: number): T {
  if (isBox(item)) return { ...item, x: item.x + dx, y: item.y + dy };
  if (item.type === "pen") return { ...item, points: item.points.map((value, n) => Math.round((value + (n % 2 ? dy : dx)) * 10) / 10) };
  return { ...item, x1: item.x1 + dx, x2: item.x2 + dx, y1: item.y1 + dy, y2: item.y2 + dy };
}

/** Copies with new ids. Lines and groups inside the copied set stay joined to each other. */
export function copied(items: Item[], dx: number, dy: number): Item[] {
  const ids = new Map<string, string>();
  const fresh = (old: string) => ids.get(old) || ids.set(old, newId()).get(old)!;
  const inside = new Set(items.map((item) => item.id));
  return items.map((item) => {
    const next = { ...moved(item, dx, dy), id: fresh(item.id) } as Item;
    if (next.group) next.group = fresh(next.group);
    if (next.type === "line") {
      next.from = next.from && inside.has(next.from) ? fresh(next.from) : undefined;
      next.to = next.to && inside.has(next.to) ? fresh(next.to) : undefined;
    }
    return next;
  });
}

/** Everything that goes along when these items move: their groups, and what lies inside a section. */
export function together(items: Item[], ids: Set<string>): Set<string> {
  const out = new Set(ids);
  for (const frame of items) {
    if (frame.type !== "frame" || !ids.has(frame.id)) continue;
    for (const item of items) {
      const box = boundsOf(item);
      if (item.id !== frame.id && !item.lock && box.x >= frame.x && box.y >= frame.y && box.x + box.w <= frame.x + frame.w && box.y + box.h <= frame.y + frame.h) out.add(item.id);
    }
  }
  return withGroups(items, out);
}

export function withGroups(items: Item[], ids: Set<string>): Set<string> {
  const groups = new Set(items.filter((item) => item.group && ids.has(item.id)).map((item) => item.group));
  return new Set([...ids, ...items.filter((item) => item.group && groups.has(item.group)).map((item) => item.id)]);
}

/** Removes items, and lets go of the lines that were joined to them, so that they stay where they are drawn. */
export function without(items: Item[], ids: Set<string>, ends: (line: LineItem) => Array<[number, number]>): Item[] {
  return items.filter((item) => !ids.has(item.id)).map((item) => {
    if (item.type !== "line" || !((item.from && ids.has(item.from)) || (item.to && ids.has(item.to)))) return item;
    const points = ends(item);
    const [x1, y1] = points[0];
    const [x2, y2] = points[points.length - 1];
    return { ...item, x1, y1, x2, y2, from: item.from && ids.has(item.from) ? undefined : item.from, to: item.to && ids.has(item.to) ? undefined : item.to };
  });
}

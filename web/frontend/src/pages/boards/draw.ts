/**
 * One drawing for the screen, the presentation, PNG and PDF: each item becomes a list of simple marks,
 * and Marks.tsx and exporting.ts only paint them. So an export always looks like the page.
 */
import { boundsOf, isBox, type Box, type Chart, type Item, type LineItem, type Page, type Theme, type WordItem } from "./model";

export type Op =
  | { k: "path"; d: string; fill?: string; stroke?: string; width?: number; dash?: boolean; opacity?: number }
  | { k: "text"; x: number; y: number; s: string; size: number; bold?: boolean; italic?: boolean; anchor?: "start" | "middle" | "end"; fill: string }
  | { k: "image"; x: number; y: number; w: number; h: number; id: string; fit: "cover" | "contain"; radius: number; alt: string };

export const FONT = '"Be Vietnam Pro", "Be Vietnam", Arial, sans-serif';
export const LEADING = 1.35;

// --- Colors ---------------------------------------------------------------------------------------

/** Checked for color-blind readers in this order, on a light and on a dark page. */
const SERIES = {
  light: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"],
  dark: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"],
};

export function isDark(hex: string): boolean {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b < 110;
}

export function color(value: string, theme: Theme): string {
  return value.startsWith("$") ? theme[value.slice(1) as keyof Theme] || theme.ink : value;
}

export const seriesColors = (paper: string) => SERIES[isDark(paper) ? "dark" : "light"];

// --- Text -----------------------------------------------------------------------------------------

let pen: CanvasRenderingContext2D | null | undefined;
let widths = new Map<string, number>();

export function fontOf(size: number, bold?: boolean, italic?: boolean): string {
  return `${italic ? "italic " : ""}${bold ? 700 : 400} ${size}px ${FONT}`;
}

export function measure(text: string, size: number, bold?: boolean, italic?: boolean): number {
  const key = `${bold ? "b" : ""}${italic ? "i" : ""}${text}`;
  let width = widths.get(key);
  if (width === undefined) {
    if (pen === undefined) pen = typeof document === "undefined" ? null : document.createElement("canvas").getContext("2d");
    if (pen) {
      pen.font = fontOf(100, bold, italic);
      width = pen.measureText(text).width / 100;
    } else width = text.length * 0.55;
    if (widths.size > 20000) widths = new Map();
    widths.set(key, width);
  }
  return width * size;
}

/** The widths change once the web font has arrived. */
export const forgetWidths = () => { widths = new Map(); };

export type Line = { s: string; indent: number; bullet?: boolean };

export function wrap(text: string, size: number, width: number, bold?: boolean, italic?: boolean): Line[] {
  const out: Line[] = [];
  for (const raw of text.split("\n")) {
    const bullet = /^\s*[-•]\s+/.exec(raw);
    const indent = bullet ? size * 1.1 : 0;
    const room = Math.max(size, width - indent);
    let line = "";
    let first = true;
    const push = () => { out.push({ s: line, indent, bullet: Boolean(bullet) && first }); first = false; line = ""; };
    for (const word of raw.slice(bullet?.[0].length || 0).split(/(?<=\s)/)) {
      if (line && measure((line + word).trimEnd(), size, bold, italic) > room) push();
      if (measure(word.trimEnd(), size, bold, italic) <= room) { line += word; continue; }
      for (const letter of word) {
        if (line && measure(line + letter, size, bold, italic) > room) push();
        line += letter;
      }
    }
    push();
  }
  return out;
}

export function textHeight(text: string, size: number, width: number, bold?: boolean, italic?: boolean): number {
  return wrap(text, size, width, bold, italic).length * size * LEADING;
}

type Style = { size: number; bold?: boolean; italic?: boolean; align: "left" | "center" | "right"; valign: "top" | "middle" | "bottom"; fill: string };

export function textOps(text: string, box: Box, style: Style, pad = 0): Op[] {
  if (!text) return [];
  const { size, bold, italic, align, valign, fill } = style;
  const width = box.w - 2 * pad;
  const lines = wrap(text, size, width, bold, italic);
  const tall = lines.length * size * LEADING;
  const top = valign === "top" ? box.y + pad : valign === "bottom" ? box.y + box.h - pad - tall : box.y + (box.h - tall) / 2;
  const out: Op[] = [];
  lines.forEach((line, n) => {
    const y = top + n * size * LEADING + size * 1.02;
    const s = line.s.trimEnd();
    const long = measure(s, size, bold, italic);
    const x = align === "left" ? box.x + pad + line.indent : align === "right" ? box.x + box.w - pad - long : box.x + pad + line.indent + (width - line.indent - long) / 2;
    if (line.bullet) out.push({ k: "text", x: x - size * 0.85, y, s: "•", size, bold, fill });
    if (s) out.push({ k: "text", x, y, s, size, bold, italic, fill });
  });
  return out;
}

/** Words in a shape or on a note get smaller until they fit. */
export function fittedSize(item: { text: string; size: number; bold: boolean; italic: boolean }, width: number, height: number): number {
  let size = item.size;
  while (size > 8 && (textHeight(item.text, size, width, item.bold, item.italic) > height || item.text.split(/\s+/).some((word) => measure(word, size, item.bold, item.italic) > width))) size -= Math.max(0.5, size * 0.06);
  return size;
}

export function cut(text: string, size: number, width: number, bold?: boolean): string {
  if (measure(text, size, bold) <= width) return text;
  let end = text.length;
  while (end > 1 && measure(`${text.slice(0, end)}…`, size, bold) > width) end -= 1;
  return `${text.slice(0, end).trimEnd()}…`;
}

// --- Shapes ---------------------------------------------------------------------------------------

export function roundRect(x: number, y: number, w: number, h: number, r: number): string {
  const c = Math.max(0, Math.min(r, w / 2, h / 2));
  if (!c) return `M${x} ${y}h${w}v${h}h${-w}Z`;
  return `M${x + c} ${y}h${w - 2 * c}a${c} ${c} 0 0 1 ${c} ${c}v${h - 2 * c}a${c} ${c} 0 0 1 ${-c} ${c}h${2 * c - w}a${c} ${c} 0 0 1 ${-c} ${-c}v${2 * c - h}a${c} ${c} 0 0 1 ${c} ${-c}Z`;
}

const circle = (x: number, y: number, r: number) => `M${x - r} ${y}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`;

export function shapePath(shape: string, { x, y, w, h }: Box): string {
  if (shape === "ellipse") return `M${x} ${y + h / 2}a${w / 2} ${h / 2} 0 1 0 ${w} 0a${w / 2} ${h / 2} 0 1 0 ${-w} 0Z`;
  if (shape === "diamond") return `M${x + w / 2} ${y}L${x + w} ${y + h / 2}L${x + w / 2} ${y + h}L${x} ${y + h / 2}Z`;
  if (shape === "triangle") return `M${x + w / 2} ${y}L${x + w} ${y + h}L${x} ${y + h}Z`;
  if (shape === "hexagon") return `M${x + w * 0.22} ${y}H${x + w * 0.78}L${x + w} ${y + h / 2}L${x + w * 0.78} ${y + h}H${x + w * 0.22}L${x} ${y + h / 2}Z`;
  return roundRect(x, y, w, h, shape === "round" ? 14 : shape === "pill" ? h / 2 : 0);
}

/** The points of a line. Same rules as route() in web/backend/app/live_boards_pptx.py. */
export function route(line: LineItem, find: (id: string) => Item | undefined): Array<[number, number]> {
  const end = (id: string | undefined, x: number, y: number): Box => {
    const item = id ? find(id) : undefined;
    return item && isBox(item) ? item : { x, y, w: 0, h: 0 };
  };
  const a = end(line.from, line.x1, line.y1);
  const b = end(line.to, line.x2, line.y2);
  const [ax, ay, bx, by] = [a.x + a.w / 2, a.y + a.h / 2, b.x + b.w / 2, b.y + b.h / 2];
  if (!line.from && !line.to) return [[ax, ay], [bx, by]];
  const side = Math.max(b.x - a.x - a.w, a.x - b.x - b.w);
  const down = Math.max(b.y - a.y - a.h, a.y - b.y - b.h);
  if (side < 0 && down < 0) return [[ax, ay], [bx, by]];
  if (side >= down) {
    const [x1, x2] = bx > ax ? [a.x + a.w, b.x] : [a.x, b.x + b.w];
    if (Math.abs(ay - by) < 6) return [[x1, (ay + by) / 2], [x2, (ay + by) / 2]];
    const middle = (x1 + x2) / 2;
    return [[x1, ay], [middle, ay], [middle, by], [x2, by]];
  }
  const [y1, y2] = by > ay ? [a.y + a.h, b.y] : [a.y, b.y + b.h];
  if (Math.abs(ax - bx) < 6) return [[(ax + bx) / 2, y1], [(ax + bx) / 2, y2]];
  const middle = (y1 + y2) / 2;
  return [[ax, y1], [ax, middle], [bx, middle], [bx, y2]];
}

function head(from: [number, number], tip: [number, number], width: number): string {
  const angle = Math.atan2(tip[1] - from[1], tip[0] - from[0]);
  const long = 6 + width * 2.6;
  const at = (turn: number) => `${tip[0] - long * Math.cos(angle + turn)} ${tip[1] - long * Math.sin(angle + turn)}`;
  return `M${tip[0]} ${tip[1]}L${at(0.42)}L${at(-0.42)}Z`;
}

function lineOps(line: LineItem, theme: Theme, paper: string, find: (id: string) => Item | undefined): Op[] {
  const points = route(line, find);
  const hue = color(line.color, theme);
  const last = points.length - 1;
  const out: Op[] = [{ k: "path", d: points.map(([x, y], n) => `${n ? "L" : "M"}${x} ${y}`).join(""), stroke: hue, width: line.width, dash: line.dash }];
  if (line.head !== "none") out.push({ k: "path", d: head(points[last - 1], points[last], line.width), fill: hue });
  if (line.head === "both") out.push({ k: "path", d: head(points[1], points[0], line.width), fill: hue });
  if (line.text) {
    const [x, y] = last === 3 ? [(points[1][0] + points[2][0]) / 2, (points[1][1] + points[2][1]) / 2] : [(points[0][0] + points[last][0]) / 2, (points[0][1] + points[last][1]) / 2];
    const wide = measure(line.text, 15) + 12;
    out.push({ k: "path", d: roundRect(x - wide / 2, y - 12, wide, 24, 5), fill: paper }, { k: "text", x, y: y + 5, s: line.text, size: 15, anchor: "middle", fill: theme.ink });
  }
  return out;
}

function penPath(points: number[]): string {
  if (points.length < 6) return `M${points[0]} ${points[1]}L${points[2]} ${points[3]}`;
  let d = `M${points[0]} ${points[1]}`;
  for (let n = 2; n < points.length - 2; n += 2) d += `Q${points[n]} ${points[n + 1]} ${(points[n] + points[n + 2]) / 2} ${(points[n + 1] + points[n + 3]) / 2}`;
  return `${d}L${points[points.length - 2]} ${points[points.length - 1]}`;
}

// --- Numbers --------------------------------------------------------------------------------------

export function full(value: number, lang: string, unit = ""): string {
  const text = value.toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: 2 });
  return unit ? (/^[$€£]$/.test(unit) ? `${unit}${text}` : unit === "%" ? `${text}%` : `${text} ${unit}`) : text;
}

export function short(value: number, lang: string, unit = ""): string {
  const size = Math.abs(value);
  if (size < 10000) return full(value, lang, unit);
  const steps: Array<[number, string]> = lang === "vi" ? [[1e9, " tỷ"], [1e6, " tr"], [1e3, "k"]] : [[1e9, "B"], [1e6, "M"], [1e3, "K"]];
  const [by, mark] = steps.find(([at]) => size >= at)!;
  const text = (value / by).toLocaleString(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: size / by < 100 ? 1 : 0 }) + mark;
  return unit ? (/^[$€£]$/.test(unit) ? `${unit}${text}` : unit === "%" ? `${text}%` : `${text} ${unit}`) : text;
}

export function ticks(low: number, high: number, count = 4): number[] {
  const span = high - low || Math.abs(high) || 1;
  const rough = span / count;
  const unit = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * unit).find((n) => n >= rough * 0.999)!;
  const start = Math.floor(low / step + 1e-9);
  const end = Math.ceil(high / step - 1e-9);
  return Array.from({ length: Math.max(2, end - start + 1) }, (_, n) => Number(((start + n) * step).toPrecision(12)));
}

// --- Charts ---------------------------------------------------------------------------------------

/** A part of a chart that answers to the pointer. */
export type Hit = Box & { label: string; rows: Array<{ name: string; value: string; color: string }>; dots?: Array<[number, number, string]> };

export function chartOps(chart: Chart, box: Box, size: number, theme: Theme, paper: string, lang: string): { ops: Op[]; hits: Hit[] } {
  const ops: Op[] = [];
  const hits: Hit[] = [];
  const hues = seriesColors(paper);
  const { labels, series, unit } = chart;
  const scale = size / 14;
  const quiet = theme.muted;
  const word = (x: number, y: number, s: string, anchor: "start" | "middle" | "end" = "start", fill = quiet, bold = false): Op => ({ k: "text", x, y, s, size, anchor, fill, bold });

  if (chart.type === "donut") {
    const all = labels.map((label, n) => ({ label, value: Math.max(0, series[0].values[n] || 0) })).filter((row) => row.value > 0);
    // Past six parts the smallest ones are one part: more colors than that cannot be told apart.
    const parts = all.length > 6 ? [...all.slice(0, 5), { label: lang === "vi" ? "Khác" : "Other", value: all.slice(5).reduce((sum, row) => sum + row.value, 0) }] : all;
    const total = parts.reduce((sum, row) => sum + row.value, 0);
    if (!total) return { ops, hits };
    const beside = box.w > box.h * 1.25;
    const rowTall = size * 1.9;
    const legendTall = beside ? 0 : parts.length * rowTall + 8;
    const r = Math.max(10, Math.min(beside ? box.w * 0.24 : box.w / 2, (box.h - legendTall) / 2) - 4);
    const [cx, cy] = [beside ? box.x + r + 4 : box.x + box.w / 2, beside ? box.y + box.h / 2 : box.y + r + 4];
    const hole = r * 0.62;
    let turn = -Math.PI / 2;
    const legendX = beside ? cx + r + 28 * scale : box.x;
    const legendY = beside ? cy - (parts.length * rowTall) / 2 : cy + r + 12;
    parts.forEach((part, n) => {
      const share = part.value / total;
      const sweep = Math.min(share * 2 * Math.PI, 2 * Math.PI - 0.0001);
      const [a, b] = [turn, turn + sweep];
      const at = (radius: number, angle: number) => `${cx + radius * Math.cos(angle)} ${cy + radius * Math.sin(angle)}`;
      const big = sweep > Math.PI ? 1 : 0;
      ops.push({ k: "path", d: `M${at(r, a)}A${r} ${r} 0 ${big} 1 ${at(r, b)}L${at(hole, b)}A${hole} ${hole} 0 ${big} 0 ${at(hole, a)}Z`, fill: hues[n], stroke: parts.length > 1 ? paper : undefined, width: 2 });
      const y = legendY + n * rowTall;
      const right = box.x + box.w;
      const value = `${short(part.value, lang, unit)} · ${full(Math.round(share * 1000) / 10, lang, "%")}`;
      ops.push({ k: "path", d: roundRect(legendX, y + size * 0.35, size * 0.8, size * 0.8, 3), fill: hues[n] });
      ops.push(word(legendX + size * 1.3, y + size * 1.1, cut(part.label, size, right - legendX - size * 1.8 - measure(value, size, true)), "start", theme.ink), word(right, y + size * 1.1, value, "end", theme.ink, true));
      const rows = [{ name: part.label, value: `${full(part.value, lang, unit)} (${full(Math.round(share * 1000) / 10, lang, "%")})`, color: hues[n] }];
      hits.push({ x: legendX, y, w: right - legendX, h: rowTall, label: "", rows });
      const mid = (a + b) / 2;
      const reach = (r + hole) / 2;
      const spot = Math.max(14, Math.min(r - hole, sweep * reach));
      hits.push({ x: cx + reach * Math.cos(mid) - spot / 2, y: cy + reach * Math.sin(mid) - spot / 2, w: spot, h: spot, label: "", rows });
      turn = b;
    });
    return { ops, hits };
  }

  let top = box.y + 4;
  if (series.length > 1) {
    let x = box.x;
    series.forEach((row, n) => {
      const wide = measure(row.name, size) + size * 2.4;
      if (x + wide > box.x + box.w && x > box.x) { x = box.x; top += size * 1.7; }
      ops.push({ k: "path", d: roundRect(x, top + size * 0.3, size * 0.8, size * 0.8, 3), fill: hues[n % 8] }, word(x + size * 1.15, top + size * 1.05, row.name, "start", theme.ink));
      x += wide;
    });
    if (unit && x + measure(unit, size) < box.x + box.w) ops.push(word(box.x + box.w, top + size * 1.05, unit, "end"));
    top += size * 2.3;
  }
  const values = series.flatMap((row) => row.values).filter((value): value is number => value !== null);
  if (!values.length) return { ops, hits };
  const line = chart.type === "line" || chart.type === "area";
  const least = Math.min(...values);
  const most = Math.max(...values);
  // Bars and areas start at zero. A line may start higher, so that a change stays visible.
  const zero = !line || chart.type === "area" || least < 0 || least < most * 0.4;
  const marks = ticks(zero ? Math.min(0, least) : least, zero ? Math.max(0, most) : most);
  const [low, high] = [marks[0], marks[marks.length - 1]];
  const single = series.length === 1;
  const rowsOf = (n: number) => series.map((row, at) => ({ name: row.name, value: row.values[n] === null ? "–" : full(row.values[n]!, lang, unit), color: hues[at % 8] }));

  if (chart.type === "hbar") {
    const nameWide = Math.min(box.w * 0.36, Math.max(...labels.map((label) => measure(label, size))) + 10);
    const valueWide = single ? Math.max(...values.map((value) => measure(short(value, lang, unit), size, true))) + 12 : 8;
    const [left, right] = [box.x + nameWide, box.x + box.w - valueWide];
    const bottom = box.y + box.h - (single ? 4 : size * 1.8);
    const at = (value: number) => left + ((value - low) / (high - low)) * (right - left);
    if (!single) marks.forEach((mark) => { ops.push({ k: "path", d: `M${at(mark)} ${top}V${bottom}`, stroke: theme.line, width: 1 }, word(at(mark), bottom + size * 1.35, short(mark, lang), "middle")); });
    const band = (bottom - top) / labels.length;
    const thick = Math.max(2, Math.min(24 * scale, (band * 0.72 - 2 * (series.length - 1)) / series.length));
    labels.forEach((label, n) => {
      const middle = top + band * (n + 0.5);
      if (band > size * 0.95 || n % Math.ceil((size * 1.1) / band) === 0) ops.push(word(left - 8, middle + size * 0.36, cut(label, size, nameWide - 10), "end", theme.ink));
      series.forEach((row, place) => {
        const value = row.values[n];
        if (value === null) return;
        const y = middle - (series.length * thick + 2 * (series.length - 1)) / 2 + place * (thick + 2);
        const [from, to] = [at(0), at(value)];
        ops.push({ k: "path", d: barPath(from, y, to, thick, false), fill: hues[place % 8] });
        if (single) ops.push(value < 0 ? word(from + 6, middle + size * 0.36, short(value, lang, unit), "start", theme.ink, true) : word(to + 6, middle + size * 0.36, short(value, lang, unit), "start", theme.ink, true));
      });
      hits.push({ x: box.x, y: middle - band / 2, w: box.w, h: band, label, rows: rowsOf(n) });
    });
    ops.push({ k: "path", d: `M${at(0)} ${top}V${bottom}`, stroke: theme.line, width: 1 });
    return { ops, hits };
  }

  const capped = !line && single && labels.length <= 12;
  const axisWide = capped ? 0 : Math.max(...marks.map((mark) => measure(short(mark, lang), size))) + 10;
  const [left, right, bottom] = [box.x + axisWide, box.x + box.w - 6, box.y + box.h - size * 1.9];
  if (capped) top += size * 1.4;
  const at = (value: number) => bottom - ((value - low) / (high - low)) * (bottom - top);
  if (!capped) marks.forEach((mark) => ops.push({ k: "path", d: `M${left} ${at(mark)}H${right}`, stroke: theme.line, width: 1 }, word(left - 8, at(mark) + size * 0.35, short(mark, lang), "end")));
  const band = (right - left) / labels.length;
  const spot = (n: number) => (line && labels.length > 1 ? left + 8 + (n * (right - left - 16)) / (labels.length - 1) : left + band * (n + 0.5));
  // Labels that do not fit side by side are skipped at an even step. Bars turn to a shorter name first.
  const widest = Math.max(...labels.map((label) => measure(label, size)));
  const step = line || labels.length > 14 ? Math.max(1, Math.ceil((widest + 14) / (line ? (right - left) / Math.max(1, labels.length - 1) : band))) : 1;
  labels.forEach((label, n) => {
    if (n % step) return;
    const s = step === 1 ? cut(label, size, line ? 1e4 : band - 4) : label;
    const half = measure(s, size) / 2;
    ops.push(word(Math.max(box.x + half, Math.min(box.x + box.w - half, spot(n))), bottom + size * 1.45, s, "middle"));
  });

  if (line) {
    const dots: Array<Array<[number, number, string]>> = labels.map(() => []);
    series.forEach((row, place) => {
      const hue = hues[place % 8];
      let d = "";
      let run: number[] = [];
      const close = () => {
        if (chart.type === "area" && run.length > 1) ops.push({ k: "path", d: `${run.map((n, k) => `${k ? "L" : "M"}${spot(n)} ${at(row.values[n]!)}`).join("")}L${spot(run[run.length - 1])} ${at(Math.max(low, 0))}L${spot(run[0])} ${at(Math.max(low, 0))}Z`, fill: hue, opacity: 0.12 });
        run = [];
      };
      row.values.forEach((value, n) => {
        if (value === null) { close(); return; }
        d += `${run.length ? "L" : "M"}${spot(n)} ${at(value)}`;
        run.push(n);
        dots[n].push([spot(n), at(value), hue]);
      });
      close();
      ops.push({ k: "path", d, stroke: hue, width: 2 * scale });
      const last = row.values.reduce<number>((found, value, n) => (value === null ? found : n), -1);
      if (last >= 0) ops.push({ k: "path", d: circle(spot(last), at(row.values[last]!), 4.5 * scale), fill: hue, stroke: paper, width: 2 });
      if (single && last >= 0) {
        // The last value stands above the part of the line that it would cover.
        const s = short(row.values[last]!, lang, unit);
        const from = spot(last) - measure(s, size, true) - 6;
        const high = Math.max(...row.values.map((value, n) => (value !== null && n <= last && spot(Math.min(last, n + 1)) >= from ? value : -Infinity)));
        ops.push(word(spot(last), at(high) - size * 0.8, s, "end", theme.ink, true));
      }
    });
    labels.forEach((label, n) => {
      const reach = labels.length > 1 ? (right - left - 16) / (labels.length - 1) : right - left;
      hits.push({ x: spot(n) - reach / 2, y: top, w: reach, h: bottom - top, label, rows: rowsOf(n), dots: dots[n] });
    });
    return { ops, hits };
  }

  const thick = Math.max(2, Math.min((single ? 40 : 24) * scale, (band * 0.72 - 2 * (series.length - 1)) / series.length));
  labels.forEach((label, n) => {
    series.forEach((row, place) => {
      const value = row.values[n];
      if (value === null) return;
      const x = spot(n) - (series.length * thick + 2 * (series.length - 1)) / 2 + place * (thick + 2);
      ops.push({ k: "path", d: barPath(at(0), x, at(value), thick, true), fill: hues[place % 8] });
      const s = short(value, lang, unit);
      if (capped && measure(s, size, true) < band + 6) ops.push(word(spot(n), Math.min(at(value), at(0)) - size * 0.5, s, "middle", theme.ink, true));
    });
    hits.push({ x: spot(n) - band / 2, y: top, w: band, h: bottom - top, label, rows: rowsOf(n) });
  });
  ops.push({ k: "path", d: `M${left} ${at(0)}H${right}`, stroke: theme.line, width: 1 });
  return { ops, hits };
}

/** A bar with a round end, square where it stands. */
function barPath(from: number, across: number, to: number, thick: number, upright: boolean): string {
  const long = Math.abs(to - from);
  const r = Math.min(4, long, thick / 2);
  const way = to >= from ? 1 : -1;
  const p = (along: number, side: number) => (upright ? `${across + side} ${along}` : `${along} ${across + side}`);
  return `M${p(from, 0)}L${p(to - way * r, 0)}Q${p(to, 0)} ${p(to, r)}L${p(to, thick - r)}Q${p(to, thick)} ${p(to - way * r, thick)}L${p(from, thick)}Z`;
}

// --- Tables and items -----------------------------------------------------------------------------

export function tableOps(rows: string[][], box: Box, size: number, theme: Theme, ink: string): Op[] {
  const [tall, wide] = [box.h / rows.length, box.w / rows[0].length];
  const out: Op[] = [];
  rows.forEach((row, r) => {
    out.push({ k: "path", d: roundRect(box.x, box.y + r * tall, box.w, tall, 0), fill: r === 0 ? theme.accent : r % 2 === 0 ? theme.soft : theme.bg });
    row.forEach((cell, c) => {
      const words = { text: cell, size, bold: r === 0, italic: false };
      const area = { x: box.x + c * wide, y: box.y + r * tall, w: wide, h: tall };
      out.push(...textOps(cell, area, { ...words, size: cell ? fittedSize(words, wide - 20, tall - 6) : size, align: "left", valign: "middle", fill: r === 0 ? theme.on : ink }, 10));
    });
  });
  out.push({ k: "path", d: roundRect(box.x, box.y, box.w, box.h, 0), stroke: theme.line, width: 1 });
  return out;
}

/** Where the words of an item go, and how large they are. Words keep inside the middle of a shape that is narrow at its edges. */
export function wordArea(item: WordItem): { box: Box; pad: number; size: number } {
  if (item.type === "text") return { box: item, pad: 0, size: item.size };
  const shape = item.type === "note" ? "rect" : item.shape;
  const inset = shape === "diamond" || shape === "triangle" ? 0.24 : shape === "ellipse" || shape === "hexagon" ? 0.14 : 0;
  const box = { x: item.x + item.w * inset, y: item.y + item.h * (shape === "triangle" ? 0.4 : inset), w: item.w * (1 - 2 * inset), h: item.h * (shape === "triangle" ? 0.56 : 1 - 2 * inset) };
  const pad = Math.min(12, item.w * 0.08, item.h * 0.12);
  return { box, pad, size: fittedSize(item, box.w - 2 * pad, box.h - 2 * pad) };
}

export function itemOps(item: Item, theme: Theme, paper: string, find: (id: string) => Item | undefined, lang: string): Op[] {
  switch (item.type) {
    case "text":
      return textOps(item.text, item, { ...item, fill: color(item.color, theme) });
    case "shape":
    case "note": {
      const shape = item.type === "note" ? "rect" : item.shape;
      const out: Op[] = [];
      if (item.type === "note") out.push({ k: "path", d: roundRect(item.x + 2, item.y + 5, item.w - 2, item.h - 1, 4), fill: "#000000", opacity: 0.1 });
      out.push({
        k: "path", d: item.type === "note" ? roundRect(item.x, item.y, item.w, item.h, 4) : shapePath(shape, item), fill: item.fill === "none" ? undefined : color(item.fill, theme),
        stroke: item.type === "shape" && item.stroke !== "none" && item.width ? color(item.stroke, theme) : undefined, width: item.type === "shape" ? item.width : undefined,
      });
      if (!item.text) return out;
      const { box, pad, size } = wordArea(item);
      return [...out, ...textOps(item.text, box, { ...item, size, fill: color(item.color, theme) }, pad)];
    }
    case "frame":
      return [
        { k: "path", d: roundRect(item.x, item.y, item.w, item.h, 12), fill: item.fill === "none" ? undefined : color(item.fill, theme), stroke: theme.line, width: 1, opacity: 0.75 },
        ...(item.text ? [{ k: "text" as const, x: item.x, y: item.y - 10, s: cut(item.text, 20, item.w, true), size: 20, bold: true, fill: theme.ink }] : []),
      ];
    case "image":
      return [{ k: "image", x: item.x, y: item.y, w: item.w, h: item.h, id: item.image, fit: item.fit, radius: item.radius, alt: item.alt }];
    case "table":
      return tableOps(item.rows, item, item.size, theme, color(item.color, theme));
    case "chart":
      return chartOps(item.chart, item, item.size, theme, paper, lang).ops;
    case "line":
      return lineOps(item, theme, paper, find);
    case "pen":
      return [{ k: "path", d: penPath(item.points), stroke: color(item.color, theme), width: item.width, opacity: item.mark ? 0.35 : undefined }];
  }
}

export const paperOf = (page: Page, theme: Theme) => (page.bg === "none" ? theme.bg : color(page.bg, theme));

export function pageOps(page: Page, theme: Theme, lang: string): Op[] {
  const items = new Map(page.items.map((item) => [item.id, item]));
  const paper = paperOf(page, theme);
  return page.items.flatMap((item) => itemOps(item, theme, paper, (id) => items.get(id), lang));
}

export function itemBounds(item: Item, find: (id: string) => Item | undefined): Box {
  const box = boundsOf(item, item.type === "line" ? route(item, find) : undefined);
  return item.type === "frame" ? { ...box, y: box.y - 34, h: box.h + 34 } : box;
}

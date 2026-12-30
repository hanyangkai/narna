/** What a dashboard shows: the figures of each part, its picture for a file, and its slides for PowerPoint. */
import { chartOps, cut, full, roundRect, short, textOps, type Op } from "./draw";
import { newId, WORDS, type CanvasDoc, type Cell, type Chart, type ChartType, type DashDoc, type Page, type Source, type Theme, type Widget } from "./model";

const numberOf = (cell: Cell | undefined): number | null => (typeof cell === "number" ? cell : null);

export function numericColumns(source: Source): string[] {
  const rows = source.rows || [];
  return (source.columns || []).filter((_, at) => {
    const cells = rows.map((row) => row[at]).filter((cell) => cell !== "" && cell !== undefined);
    return cells.length > 0 && cells.filter((cell) => typeof cell === "number").length >= cells.length * 0.8;
  });
}

function combine(values: number[], math: Widget["math"]): number | null {
  if (!values.length) return null;
  const sum = values.reduce((total, value) => total + value, 0);
  if (math === "avg") return sum / values.length;
  if (math === "count") return values.length;
  if (math === "max") return values.reduce((a, b) => Math.max(a, b));
  if (math === "min") return values.reduce((a, b) => Math.min(a, b));
  if (math === "last") return values[values.length - 1];
  return sum;
}

export type Figure =
  | { state: "empty" }
  | { state: "missing" }
  | { state: "kpi"; value: number; before: number | null; name: string }
  | { state: "chart"; chart: Chart }
  | { state: "table"; columns: string[]; rows: Cell[][]; numeric: boolean[]; hidden: number }
  | { state: "text" };

/** Works out one part from the rows of its source. */
export function figureOf(widget: Widget, sources: Source[]): Figure {
  if (widget.type === "text") return { state: "text" };
  const source = sources.find((row) => row.id === widget.source);
  if (!source || source.problem) return { state: "missing" };
  const columns = source.columns || [];
  const rows = source.rows || [];
  if (!rows.length) return { state: "empty" };
  const at = (name: string) => columns.indexOf(name);
  const values = (widget.values || []).filter((name) => at(name) >= 0);
  if (widget.type === "table") {
    const names = values.length ? [...(widget.label && at(widget.label) >= 0 && !values.includes(widget.label) ? [widget.label] : []), ...values] : columns;
    let kept = rows.map((row) => names.map((name) => row[at(name)]));
    const by = names.findIndex((name) => numericColumns(source).includes(name));
    if (widget.order !== "given" && by >= 0) kept = [...kept].sort((a, b) => ((numberOf(b[by]) ?? -Infinity) - (numberOf(a[by]) ?? -Infinity)) * (widget.order === "low" ? -1 : 1));
    const shown = kept.slice(0, widget.top || 200);
    return { state: "table", columns: names, rows: shown, numeric: names.map((name) => numericColumns(source).includes(name)), hidden: kept.length - shown.length };
  }
  if (widget.type === "kpi") {
    if (widget.math === "count" && !values.length) return { state: "kpi", value: rows.length, before: null, name: "" };
    if (!values.length) return { state: "missing" };
    const found = rows.map((row) => numberOf(row[at(values[0])])).filter((value): value is number => value !== null);
    const value = combine(found, widget.math);
    if (value === null) return { state: "empty" };
    const label = widget.label && at(widget.label) >= 0 ? at(widget.label) : -1;
    return { state: "kpi", value, before: widget.math === "last" && found.length > 1 ? found[found.length - 2] : null, name: label >= 0 && widget.math === "last" ? String(rows[rows.length - 1][label]) : "" };
  }
  const label = at(widget.label || "");
  const counting = widget.math === "count";
  if (label < 0 || (!values.length && !counting)) return { state: "missing" };
  // Rows with the same name are one bar.
  const groups = new Map<string, Cell[][]>();
  for (const row of rows) {
    const name = String(row[label] ?? "").trim();
    if (name) groups.set(name, [...(groups.get(name) || []), row]);
  }
  const names = counting ? [""] : values;
  let table = [...groups].map(([name, found]) => ({ name, values: names.map((column) => (counting ? found.length : combine(found.map((row) => numberOf(row[at(column)])).filter((value): value is number => value !== null), widget.math))) }));
  if (widget.order === "high" || widget.order === "low") table.sort((a, b) => ((b.values[0] ?? -Infinity) - (a.values[0] ?? -Infinity)) * (widget.order === "low" ? -1 : 1));
  const most = Math.min(widget.top || 60, 60);
  if (table.length > most) table = widget.top || !["line", "area"].includes(widget.type) ? table.slice(0, most) : table.slice(-most);
  if (!table.length) return { state: "empty" };
  return { state: "chart", chart: { type: widget.type as ChartType, labels: table.map((row) => dayName(row.name)), series: names.map((name, n) => ({ name, values: table.map((row) => row.values[n]) })), unit: widget.unit || "" } };
}

/** 2026-12-30 reads as 30/12 under a chart. */
const dayName = (name: string) => name.replace(/^\d{4}-(\d\d)-(\d\d)$/, "$2/$1");

export function change(value: number, before: number | null): number | null {
  return before ? Math.round(((value - before) / Math.abs(before)) * 1000) / 10 : null;
}

export const cellText = (cell: Cell | undefined, lang: string) => (typeof cell === "number" ? full(cell, lang) : String(cell ?? ""));

export function bigNumber(value: number, unit: string | undefined, lang: string): string {
  return Math.abs(value) >= 1e6 ? short(value, lang, unit) : full(Math.round(value * 100) / 100, lang, unit);
}

/** Text from a spreadsheet, a CSV file or a Markdown table, as rows. */
export function parseTable(text: string): string[][] {
  const lines = text.replace(/\r\n?/g, "\n").split("\n").filter((line) => line.trim());
  if (!lines.length) return [];
  if (lines.length > 1 && lines[0].includes("|") && /^[\s|:-]+$/.test(lines[1])) {
    return lines.filter((_, n) => n !== 1).map((line) => line.trim().replace(/^\||\|$/g, "").split("|").map((cell) => cell.trim()));
  }
  const split = lines[0].includes("\t") ? "\t" : lines[0].split(";").length > lines[0].split(",").length ? ";" : ",";
  const rows: string[][] = [[]];
  let cell = "";
  let quoted = false;
  const source = text.replace(/\r\n?/g, "\n");
  for (let n = 0; n < source.length; n += 1) {
    const letter = source[n];
    if (quoted) {
      if (letter === '"' && source[n + 1] === '"') { cell += '"'; n += 1; } else if (letter === '"') quoted = false;
      else cell += letter;
    } else if (letter === '"' && !cell) quoted = true;
    else if (letter === split) { rows[rows.length - 1].push(cell.trim()); cell = ""; }
    else if (letter === "\n") { rows[rows.length - 1].push(cell.trim()); cell = ""; rows.push([]); }
    else cell += letter;
  }
  rows[rows.length - 1].push(cell.trim());
  return rows.filter((row) => row.some(Boolean));
}

/** Reads 1200000, 1.200.000, 1,200,000, 12,5 and 45%. A code such as 0901 stays text. */
export function readCell(text: string): Cell {
  const raw = text.trim().replace(/\u00a0/g, "").replace(/\s*(đ|₫|vnd|vnđ|%)$/i, "");
  if (!/^-?\d[\d.,]*$/.test(raw) || /^0\d+$/.test(raw)) return text.trim();
  if (/^-?\d{1,3}([.,]\d{3})+$/.test(raw)) return Number(raw.replace(/[.,]/g, ""));
  if (/^-?\d+([.,]\d+)?$/.test(raw)) return Number(raw.replace(",", "."));
  if (/^-?\d{1,3}(\.\d{3})+,\d+$/.test(raw)) return Number(raw.replace(/\./g, "").replace(",", "."));
  if (/^-?\d{1,3}(,\d{3})+\.\d+$/.test(raw)) return Number(raw.replace(/,/g, ""));
  return text.trim();
}

export function sourceFrom(title: string, rows: string[][]): Source | null {
  if (rows.length < 2) return null;
  const width = Math.min(30, Math.max(...rows.map((row) => row.length)));
  const columns: string[] = [];
  for (let n = 0; n < width; n += 1) {
    const name = rows[0][n]?.slice(0, 60) || `Cột ${n + 1}`;
    let free = name;
    for (let again = 2; columns.includes(free); again += 1) free = `${name} ${again}`;
    columns.push(free);
  }
  return { id: newId("s"), title, kind: "table", columns, rows: rows.slice(1, 3001).map((row) => columns.map((_, n) => readCell(row[n] || ""))), at: new Date().toISOString() };
}

// --- A picture of the whole dashboard, for PNG and PDF --------------------------------------------

/** Lines of parts, each up to 12 wide. */
export function lines(widgets: Widget[]): Widget[][] {
  const out: Widget[][] = [];
  let left = 0;
  for (const widget of widgets) {
    if (widget.span > left) { out.push([]); left = 12; }
    out[out.length - 1].push(widget);
    left -= widget.span;
  }
  return out;
}

export function dashboardOps(title: string, doc: DashDoc, sources: Source[], lang: string, note: string): { ops: Op[]; w: number; h: number } {
  const theme = doc.theme;
  const [w, edge, gap] = [1280, 40, 20];
  const ops: Op[] = [
    { k: "text", x: edge, y: 74, s: title, size: 32, bold: true, fill: theme.ink },
    { k: "text", x: edge, y: 104, s: note, size: 14, fill: theme.muted },
  ];
  let y = 132;
  for (const line of lines(doc.widgets)) {
    const made = line.map((widget) => ({ widget, figure: figureOf(widget, sources), wide: ((w - 2 * edge + gap) * widget.span) / 12 - gap }));
    const tall = Math.max(...made.map(({ widget, figure, wide }) => (
      figure.state === "kpi" ? 124 : figure.state === "table" ? 74 + 34 * (Math.min(40, figure.rows.length) + 1) : figure.state === "text" ? 74 + textOps(widget.text || " ", { x: 0, y: 0, w: wide - 40, h: 0 }, { size: 16, align: "left", valign: "top", fill: theme.ink }).length * 21.6
        : figure.state === "chart" ? (figure.chart.type === "hbar" ? Math.max(260, 90 + figure.chart.labels.length * 34) : 340) : 124)));
    let x = edge;
    for (const { widget, figure, wide } of made) {
      ops.push({ k: "path", d: roundRect(x, y, wide, tall, 12), fill: theme.bg, stroke: theme.line, width: 1 });
      ops.push({ k: "text", x: x + 20, y: y + 32, s: cut(widget.title, 16, wide - 40), size: 16, bold: figure.state !== "kpi", fill: figure.state === "kpi" ? theme.muted : theme.ink });
      const area = { x: x + 20, y: y + 50, w: wide - 40, h: tall - 68 };
      if (figure.state === "kpi") {
        ops.push({ k: "text", x: x + 20, y: y + 78, s: bigNumber(figure.value, widget.unit, lang), size: 34, bold: true, fill: theme.ink });
        const moved = change(figure.value, figure.before);
        if (moved !== null) ops.push({ k: "text", x: x + 20, y: y + 104, s: `${moved > 0 ? "▲" : moved < 0 ? "▼" : "="} ${full(Math.abs(moved), lang, "%")} ${lang === "vi" ? "so với kỳ trước" : "vs previous"}`, size: 14, fill: theme.muted });
      } else if (figure.state === "chart") ops.push(...chartOps(figure.chart, area, 14, theme, theme.bg, lang).ops);
      else if (figure.state === "text") ops.push(...textOps(widget.text || "", area, { size: 16, align: "left", valign: "top", fill: theme.ink }));
      else if (figure.state === "table") {
        const each = area.w / figure.columns.length;
        [figure.columns, ...figure.rows.slice(0, 40)].forEach((row, r) => {
          row.forEach((cell, c) => {
            const right = figure.numeric[c];
            ops.push({ k: "text", x: right ? area.x + (c + 1) * each - 6 : area.x + c * each, y: area.y + r * 34 + 22, s: cut(cellText(cell, lang), 14, each - 12), size: 14, bold: r === 0, anchor: right ? "end" : "start", fill: r === 0 ? theme.muted : theme.ink });
          });
          ops.push({ k: "path", d: `M${area.x} ${area.y + (r + 1) * 34}H${area.x + area.w}`, stroke: theme.line, width: 1 });
        });
      }
      x += wide + gap;
    }
    y += tall + gap;
  }
  return { ops, w, h: y + 20 };
}

/** The same figures as slides, with charts that stay editable in PowerPoint. */
export function dashboardSlides(title: string, doc: DashDoc, sources: Source[], lang: string, note: string): CanvasDoc {
  const theme: Theme = doc.theme;
  const words = (x: number, y: number, w: number, h: number, text: string, size: number, more: object = {}) => ({ id: newId(), type: "text" as const, ...WORDS, x, y, w, h, text, size, ...more });
  const pages: Page[] = [];
  const page = (name: string, items: Page["items"], notes = "") => pages.push({ id: newId("p"), bg: "$bg", notes, items: [words(64, 48, 1152, 56, name, 34, { bold: true }), ...items] });
  const kpis = doc.widgets.map((widget) => ({ widget, figure: figureOf(widget, sources) })).filter((row) => row.figure.state === "kpi");
  const cards = kpis.slice(0, 8).flatMap(({ widget, figure }, n) => {
    if (figure.state !== "kpi") return [];
    const [x, y] = [64 + (n % 4) * 294, 170 + Math.floor(n / 4) * 220];
    const moved = change(figure.value, figure.before);
    return [
      { id: newId(), type: "shape" as const, shape: "round" as const, ...WORDS, x, y, w: 270, h: 190, fill: "$soft", stroke: "none", width: 0 },
      words(x + 22, y + 22, 230, 30, widget.title, 18, { color: "$muted" }), words(x + 22, y + 62, 236, 56, bigNumber(figure.value, widget.unit, lang), 34, { bold: true, color: "$accent" }),
      ...(moved === null ? [] : [words(x + 22, y + 134, 236, 28, `${moved > 0 ? "▲" : moved < 0 ? "▼" : "="} ${full(Math.abs(moved), lang, "%")}`, 18, { color: "$muted" })]),
    ];
  });
  page(title, [words(64, 108, 1152, 30, note, 16, { color: "$muted" }), ...cards]);
  for (const widget of doc.widgets) {
    const figure = figureOf(widget, sources);
    if (figure.state === "chart") page(widget.title, [{ id: newId(), type: "chart", x: 64, y: 130, w: 1152, h: 530, chart: figure.chart, size: 16 }]);
    else if (figure.state === "text") page(widget.title || title, [words(64, 130, 1152, 530, widget.text || "", 22)]);
    else if (figure.state === "table") {
      for (let from = 0; from < Math.min(figure.rows.length, 60); from += 12) {
        const rows = [figure.columns, ...figure.rows.slice(from, from + 12)].map((row) => row.slice(0, 12).map((cell) => cellText(cell, lang)));
        page(widget.title, [{ id: newId(), type: "table", x: 64, y: 130, w: 1152, h: rows.length * 42, rows, size: 16, color: "$ink" }]);
      }
    }
  }
  return { v: 1, theme, w: 1280, h: 720, pages };
}

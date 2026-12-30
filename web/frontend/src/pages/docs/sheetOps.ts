/** Changes to a sheet. Each one returns new sheets and leaves the old ones as they are, so that undo can go back. */

import { address, autoFormat, Calc, type Cell, isFail, movedFormula, readAddress, readTyped, renamedFormula, type SheetData, shiftedFormula, show, type Value } from "./formula";

export type Area = { top: number; left: number; bottom: number; right: number };
export const LIMIT = { rows: 2000, cols: 52, sheets: 20 };

export const areaOf = (a: { row: number; col: number }, b: { row: number; col: number }): Area => ({
  top: Math.min(a.row, b.row), left: Math.min(a.col, b.col), bottom: Math.max(a.row, b.row), right: Math.max(a.col, b.col),
});
export const areaName = (area: Area) => (area.top === area.bottom && area.left === area.right ? address(area.top, area.left) : `${address(area.top, area.left)}:${address(area.bottom, area.right)}`);

const replace = (sheets: SheetData[], index: number, sheet: SheetData) => sheets.map((row, at) => (at === index ? sheet : row));

/** A formula is kept with commas, as Excel files need them. */
export const typed = (raw: string) => (raw[0] === "=" ? raw.split(/("(?:[^"]|"")*")/).map((part, at) => (at % 2 ? part : part.replace(/;/g, ","))).join("") : raw);

export function setCells(sheets: SheetData[], index: number, changes: Record<string, Partial<Cell>>): SheetData[] {
  const sheet = sheets[index];
  const cells = { ...sheet.cells };
  let { rows, cols } = sheet;
  for (const [key, change] of Object.entries(changes)) {
    const [row, col] = readAddress(key) as [number, number];
    if (row >= LIMIT.rows || col >= LIMIT.cols) continue;
    const next: Cell = { ...cells[key], ...change };
    for (const name of Object.keys(next) as Array<keyof Cell>) if (!next[name]) delete next[name];
    if (Object.keys(next).length) cells[key] = next;
    else delete cells[key];
    rows = Math.max(rows, row + 1);
    cols = Math.max(cols, col + 1);
  }
  return replace(sheets, index, { ...sheet, cells, rows, cols });
}

export function eachCell(area: Area, change: (key: string, row: number, col: number) => Partial<Cell>): Record<string, Partial<Cell>> {
  const out: Record<string, Partial<Cell>> = {};
  for (let row = area.top; row <= area.bottom; row += 1) for (let col = area.left; col <= area.right; col += 1) out[address(row, col)] = change(address(row, col), row, col);
  return out;
}

/** Add rows or columns before a place (count above 0) or take them away from it (below 0). Formulas on every sheet follow. */
export function shift(sheets: SheetData[], index: number, axis: "row" | "col", at: number, count: number): SheetData[] {
  const target = sheets[index];
  const size = axis === "row" ? "rows" : "cols";
  const next = target[size] + count;
  if (next < 1 || next > LIMIT[size]) return sheets;
  return sheets.map((sheet, here) => {
    const cells: Record<string, Cell> = {};
    for (const [key, cell] of Object.entries(sheet.cells)) {
      const [row, col] = readAddress(key) as [number, number];
      const now = axis === "row" ? row : col;
      let to = now;
      if (here === index) {
        if (count < 0 && now >= at && now < at - count) continue;
        if (now >= at) to = now + count;
      }
      const v = cell.v?.[0] === "=" ? shiftedFormula(cell.v, sheet.name, target.name, axis, at, count) : cell.v;
      cells[axis === "row" ? address(to, col) : address(row, to)] = v === cell.v ? cell : { ...cell, v };
    }
    if (here !== index) return { ...sheet, cells };
    const widths: Record<string, number> = {};
    for (const [key, width] of Object.entries(sheet.widths)) {
      const col = Number(key);
      if (axis === "row" || col < at) widths[key] = width;
      else if (count > 0 || col >= at - count) widths[String(col + count)] = width;
    }
    return { ...sheet, cells, widths, [size]: next, tick: sheet.tick + 1 };
  });
}

/** Sort whole rows of the area by one column. Formulas keep pointing at their own row. */
export function sortArea(sheets: SheetData[], index: number, area: Area, col: number, down: boolean): SheetData[] {
  const calc = new Calc(sheets);
  const sheet = sheets[index];
  const rank = (value: Value) => (value === null || value === "" || isFail(value) ? 2 : typeof value === "number" ? 0 : 1);
  const order = Array.from({ length: area.bottom - area.top + 1 }, (_, at) => ({ row: area.top + at, value: calc.value(index, area.top + at, col) }));
  order.sort((a, b) => {
    const [x, y] = [rank(a.value), rank(b.value)];
    if (x === 2 || y === 2) return x === y ? 0 : x - y; // empty rows stay at the end either way
    const way = x !== y ? x - y : typeof a.value === "number" ? a.value - (b.value as number) : String(a.value).localeCompare(String(b.value), "vi", { numeric: true });
    return down ? -way : way;
  });
  const cells = { ...sheet.cells };
  for (const key of Object.keys(eachCell(area, () => ({})))) delete cells[key];
  order.forEach(({ row }, at) => {
    for (let c = area.left; c <= area.right; c += 1) {
      const cell = sheet.cells[address(row, c)];
      if (cell) cells[address(area.top + at, c)] = cell.v?.[0] === "=" ? { ...cell, v: movedFormula(cell.v, area.top + at - row, 0) } : cell;
    }
  });
  return replace(sheets, index, { ...sheet, cells, tick: sheet.tick + 1 });
}

/** The first row of the area looks like a header: text only, above a row that has a number. */
export function hasHeader(calc: Calc, index: number, area: Area): boolean {
  if (area.bottom === area.top) return false;
  const row = (at: number) => Array.from({ length: area.right - area.left + 1 }, (_, c) => calc.value(index, at, area.left + c));
  return row(area.top).every((value) => value === null || typeof value === "string") && row(area.top + 1).some((value) => typeof value === "number");
}

/** The filled part of a sheet, or null when it is empty. */
export function usedArea(sheet: SheetData): Area | null {
  let area: Area | null = null;
  for (const [key, cell] of Object.entries(sheet.cells)) {
    if (!cell.v) continue;
    const [row, col] = readAddress(key) as [number, number];
    area = area ? { top: Math.min(area.top, row), left: Math.min(area.left, col), bottom: Math.max(area.bottom, row), right: Math.max(area.right, col) } : { top: row, left: col, bottom: row, right: col };
  }
  return area;
}

/** Repeat the source over the rest of the target: Ctrl+D, or a drag of the corner. Formulas move along, and 1, 2 goes on with 3, 4. */
export function extend(sheets: SheetData[], index: number, source: Area, target: Area): SheetData[] {
  const old = sheets[index].cells;
  const [height, width] = [source.bottom - source.top + 1, source.right - source.left + 1];
  const steps = new Map<number, { last: number; step: number; format?: string }>();
  if (height > 1 && target.bottom > source.bottom) {
    for (let col = source.left; col <= source.right; col += 1) {
      const list = Array.from({ length: height }, (_, at) => readTyped(old[address(source.top + at, col)]?.v || ""));
      const values = list.map((item) => item.value);
      const step = Number(values[1]) - Number(values[0]);
      if (list.every((item, at) => typeof item.value === "number" && (!at || Number(item.value) - Number(values[at - 1]) === step))) steps.set(col, { last: values[height - 1] as number, step, format: list[0].format });
    }
  }
  return setCells(sheets, index, eachCell(target, (_key, row, col) => {
    if (row >= source.top && row <= source.bottom && col >= source.left && col <= source.right) return {};
    const [fromRow, fromCol] = [source.top + ((((row - source.top) % height) + height) % height), source.left + ((((col - source.left) % width) + width) % width)];
    const cell = old[address(fromRow, fromCol)];
    const run = row > source.bottom ? steps.get(col) : undefined;
    let v = cell?.v?.[0] === "=" ? movedFormula(cell.v, row - fromRow, col - fromCol) : cell?.v || "";
    if (run) {
      const next = run.last + run.step * (row - source.bottom);
      v = run.format === "date" ? show(next, "date", "vi") : run.format === "percent" ? `${Number((next * 100).toPrecision(12))}%` : String(Number(next.toPrecision(12)));
    }
    return { ...EMPTY, ...cell, ...(run?.format && run.format !== "date" && run.format !== "percent" && !cell?.f ? { f: run.format } : {}), v };
  }));
}

/** Clears everything a cell may have. */
export const EMPTY: Partial<Cell> = { v: "", f: "", a: "", bg: "", b: undefined, i: undefined };

/** Text for the clipboard, as other spreadsheets read it. */
export function toTsv(area: Area, text: (row: number, col: number) => string): string {
  const quote = (value: string) => (/[\t\n"]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value);
  return Array.from({ length: area.bottom - area.top + 1 }, (_, r) => Array.from({ length: area.right - area.left + 1 }, (_, c) => quote(text(area.top + r, area.left + c))).join("\t")).join("\n");
}

export function fromTsv(text: string): string[][] {
  const rows: string[][] = [[]];
  const pattern = /("(?:[^"]|"")*"(?=[\t\n]|$)|[^\t\n]*)(\t|\n|$)/g;
  const source = text.replace(/\r\n?/g, "\n").replace(/\n$/, "");
  let match: RegExpExecArray | null;
  while ((match = pattern.exec(source))) {
    const value = match[1];
    rows[rows.length - 1].push(value[0] === '"' && value.length > 1 && value.endsWith('"') ? value.slice(1, -1).replace(/""/g, '"') : value);
    if (match[2] === "\n") rows.push([]);
    if (match[2] === "" || pattern.lastIndex > source.length) break;
  }
  return rows;
}

/** A CSV for Excel. Text that a spreadsheet would run as a formula gets a mark in front. */
export function toCsv(area: Area, text: (row: number, col: number) => string): string {
  const cell = (value: string) => {
    const safe = /^[=+\-@\t\r]/.test(value) && !/^-?[\d.,]+\s*[%₫]?$/.test(value) ? `'${value}` : value;
    return /[",\n;]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
  };
  return `\ufeff${Array.from({ length: area.bottom - area.top + 1 }, (_, r) => Array.from({ length: area.right - area.left + 1 }, (_, c) => cell(text(area.top + r, area.left + c))).join(",")).join("\r\n")}\r\n`;
}

const CLEAN = /[[\]:*?/\\'!"]/g;
/** A sheet name that Excel takes and that no other sheet has. */
export function sheetName(sheets: SheetData[], wanted: string, except = -1): string {
  const base = wanted.replace(CLEAN, " ").replace(/\s+/g, " ").trim().slice(0, 26) || "Sheet";
  const taken = new Set(sheets.filter((_, at) => at !== except).map((sheet) => sheet.name.toLowerCase()));
  let name = base;
  for (let n = 2; taken.has(name.toLowerCase()); n += 1) name = `${base.slice(0, 23)} ${n}`;
  return name;
}

export function renameSheet(sheets: SheetData[], index: number, wanted: string): SheetData[] {
  const from = sheets[index].name;
  const to = sheetName(sheets, wanted, index);
  if (to === from) return sheets;
  return sheets.map((sheet, at) => ({
    ...sheet, name: at === index ? to : sheet.name,
    cells: Object.fromEntries(Object.entries(sheet.cells).map(([key, cell]) => [key, cell.v?.[0] === "=" ? { ...cell, v: renamedFormula(cell.v, from, to) } : cell])),
  }));
}

export function newSheet(sheets: SheetData[]): SheetData {
  return { name: sheetName(sheets, `Sheet${sheets.length + 1}`), rows: 100, cols: 26, cells: {}, widths: {}, tick: 0 };
}

export const cellFormat = (cell: Cell | undefined) => cell?.f || (cell?.v ? autoFormat(cell.v) : undefined);

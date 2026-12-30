/** Joins two people's changes to the same starting point. */

import type { SheetData } from "./formula";

type Hunk = { from: number; to: number; items: string[] };

/** What changed between two lists, as ranges of the first one. */
export function hunks(base: string[], next: string[]): Hunk[] {
  let start = 0;
  while (start < base.length && start < next.length && base[start] === next[start]) start += 1;
  let end = 0;
  while (end < base.length - start && end < next.length - start && base[base.length - 1 - end] === next[next.length - 1 - end]) end += 1;
  const a = base.slice(start, base.length - end);
  const b = next.slice(start, next.length - end);
  if (!a.length && !b.length) return [];
  // Two long rewritten documents: one change is good enough, and the table below would be too large.
  if (!a.length || !b.length || a.length * b.length > 4_000_000) return [{ from: start, to: start + a.length, items: b }];
  const width = b.length + 1;
  const same = new Uint32Array((a.length + 1) * width);
  for (let i = a.length - 1; i >= 0; i -= 1)
    for (let j = b.length - 1; j >= 0; j -= 1) same[i * width + j] = a[i] === b[j] ? same[(i + 1) * width + j + 1] + 1 : Math.max(same[(i + 1) * width + j], same[i * width + j + 1]);
  const out: Hunk[] = [];
  let [i, j] = [0, 0];
  while (i < a.length || j < b.length) {
    if (i < a.length && j < b.length && a[i] === b[j]) {
      i += 1;
      j += 1;
      continue;
    }
    const hunk: Hunk = { from: start + i, to: start + i, items: [] };
    while ((i < a.length || j < b.length) && !(i < a.length && j < b.length && a[i] === b[j])) {
      if (j >= b.length || (i < a.length && same[(i + 1) * width + j] >= same[i * width + j + 1])) i += 1;
      else hunk.items.push(b[j++]);
    }
    hunk.to = start + i;
    out.push(hunk);
  }
  return out;
}

/** Both sets of changes. Where both changed the same block, mine stays and clash is true. */
export function mergeBlocks(base: string[], mine: string[], theirs: string[]): { items: string[]; clash: boolean } {
  const [left, right] = [hunks(base, mine), hunks(base, theirs)];
  const out: string[] = [];
  let clash = false;
  let [at, i, j] = [0, 0, 0];
  while (i < left.length || j < right.length) {
    const [a, b] = [left[i], right[j]];
    if (a && b && a.from <= b.to && b.from <= a.to) {
      if (a.from === b.from && a.to === b.to && a.items.join("\0") === b.items.join("\0")) {
        out.push(...base.slice(at, a.from), ...a.items);
        at = a.to;
        i += 1;
        j += 1;
        continue;
      }
      // Two additions at one place are both kept. Anything else at one place is a clash.
      if (a.from === a.to && b.from === b.to) {
        out.push(...base.slice(at, a.from), ...b.items, ...a.items);
        at = a.to;
        i += 1;
        j += 1;
        continue;
      }
      if (a.to === b.from && a.from < a.to && b.from < b.to) {
        out.push(...base.slice(at, a.from), ...a.items);
        at = a.to;
        i += 1;
        continue;
      }
      if (b.to === a.from && a.from < a.to && b.from < b.to) {
        out.push(...base.slice(at, b.from), ...b.items);
        at = b.to;
        j += 1;
        continue;
      }
      clash = true;
      out.push(...base.slice(at, Math.max(at, a.from)), ...a.items);
      at = Math.max(at, a.to);
      i += 1;
      while (right[j] && right[j].from <= a.to) {
        at = Math.max(at, right[j].to);
        j += 1;
      }
      continue;
    }
    const first = !b || (a && a.from < b.from) ? a : b;
    out.push(...base.slice(at, Math.max(at, first.from)), ...first.items);
    at = Math.max(at, first.to);
    if (first === a) i += 1;
    else j += 1;
  }
  return { items: [...out, ...base.slice(at)], clash };
}

/** The server writes the parts of a cell in its own order, so the order must not count. */
const flat = (value: unknown) => JSON.stringify(value, (_key, part: unknown) => (part && typeof part === "object" && !Array.isArray(part) ? Object.fromEntries(Object.entries(part).sort(([a], [b]) => (a < b ? -1 : 1))) : part));
const same = (a: unknown, b: unknown) => a === b || flat(a) === flat(b);

/** Cell by cell. When one side moved rows or columns and the other changed the sheet too, mine stays whole and clash is true. */
export function mergeSheets(base: SheetData[], mine: SheetData[], theirs: SheetData[]): { items: SheetData[]; clash: boolean } {
  if (same(base, theirs)) return { items: mine, clash: false };
  if (same(base, mine)) return { items: theirs, clash: false };
  const byName = (list: SheetData[]) => new Map(list.map((sheet) => [sheet.name, sheet]));
  const [old, other] = [byName(base), byName(theirs)];
  let clash = false;
  const items: SheetData[] = [];
  for (const sheet of mine) {
    const [before, their] = [old.get(sheet.name), other.get(sheet.name)];
    if (!before) {
      if (their) clash = true;
      items.push(sheet);
    } else if (!their) {
      if (same(before, sheet)) continue; // they removed or renamed it, and I did not touch it
      clash = true;
      items.push(sheet);
    } else if (same(before, sheet)) items.push(their);
    else if (same(before, their)) items.push(sheet);
    else if (before.tick !== sheet.tick || before.tick !== their.tick) {
      clash = true;
      items.push(sheet);
    } else {
      const cells = { ...sheet.cells };
      for (const key of new Set([...Object.keys(before.cells), ...Object.keys(their.cells)])) {
        if (same(before.cells[key], their.cells[key])) continue;
        if (!same(before.cells[key], sheet.cells[key]) && !same(sheet.cells[key], their.cells[key])) {
          clash = true;
          continue;
        }
        if (their.cells[key]) cells[key] = their.cells[key];
        else delete cells[key];
      }
      items.push({ ...sheet, cells, widths: { ...their.widths, ...sheet.widths }, rows: Math.max(sheet.rows, their.rows), cols: Math.max(sheet.cols, their.cols) });
    }
  }
  for (const sheet of theirs) if (!old.has(sheet.name) && !items.some((row) => row.name === sheet.name)) items.push(sheet);
  return items.length ? { items, clash } : { items: mine, clash: true };
}

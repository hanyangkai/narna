import { type ClipboardEvent, type KeyboardEvent, type PointerEvent, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { askDoc, canEdit, downloadDoc, type OpenDoc, saveBlob, type SheetChanges, saveDoc } from "./docsApi";
import { address, Calc, type Cell, columnName, isFail, movedFormula, readAddress, type SheetData, show } from "./formula";
import { mergeSheets } from "./merge";
import { AskPanel, NotesPanel, PeoplePanel, VersionsPanel } from "./Panels";
import { type Area, areaName, areaOf, cellFormat, eachCell, EMPTY, extend, fromTsv, hasHeader, LIMIT, newSheet, renameSheet, setCells, shift, sortArea, toCsv, toTsv, typed, usedArea } from "./sheetOps";
import { DocHead, Item, Menu, type PanelName } from "./Shell";
import { put, useDocText } from "./text";
import { useLiveDoc } from "./useLiveDoc";

const ROW = 28;
const HEAD = 46;
const WIDTH = 110;
const COLORS = ["#d9f0ee", "#fef3c7", "#fee2e2", "#dbeafe", "#ede9fe"];
type Place = { row: number; col: number };
type Edit = { text: string; bar: boolean };
type Clip = { text: string; area: Area; cells: Record<string, Cell>; index: number; cut: boolean };

const read = (content: string) => (JSON.parse(content) as { sheets: SheetData[] }).sheets;
const write = (sheets: SheetData[]) => JSON.stringify({ sheets });
const clamp = (value: number, high: number) => Math.max(0, Math.min(high, value));
const within = (area: Area, row: number, col: number) => row >= area.top && row <= area.bottom && col >= area.left && col <= area.right;

/** The first rows of each sheet, to look at. */
export function SheetView({ content }: { content: string }) {
  const { lang } = useDocText();
  const sheets = useMemo(() => read(content), [content]);
  const calc = useMemo(() => new Calc(sheets), [sheets]);
  return (
    <>
      {sheets.map((sheet, index) => {
        const area = usedArea(sheet);
        return (
          <div key={sheet.name} className="docs-peek">
            <small>{sheet.name}</small>
            {area && <table><tbody>{Array.from({ length: Math.min(30, area.bottom + 1) }, (_, row) => <tr key={row}>{Array.from({ length: Math.min(12, area.right + 1) }, (_, col) => <td key={col}>{calc.text(index, row, col, lang)}</td>)}</tr>)}</tbody></table>}
          </div>
        );
      })}
    </>
  );
}

export default function SheetEditor({ doc, apiKey, first }: { doc: OpenDoc; apiKey: string; first?: string }) {
  const { x, lang } = useDocText();
  const may = canEdit(doc);
  const [title, setTitle] = useState(doc.title);
  const [panel, setPanel] = useState<PanelName>(first ? "ask" : "");
  const [sheets, setSheets] = useState(() => read(doc.content));
  const [tab, setTab] = useState(0);
  const [anchor, setAnchor] = useState<Place>({ row: 0, col: 0 });
  const [head, setHead] = useState<Place>({ row: 0, col: 0 });
  const [edit, setEdit] = useState<Edit | null>(null);
  const [filling, setFilling] = useState<Area | null>(null);
  const [renaming, setRenaming] = useState<string | null>(null);
  const [view, setView] = useState({ top: 0, height: 600 });
  const [sizing, setSizing] = useState<{ col: number; width: number } | null>(null);
  const [past, setPast] = useState<{ back: SheetData[][]; next: SheetData[][] }>({ back: [], next: [] });
  const now = useRef(sheets);
  const box = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const bar = useRef<HTMLInputElement>(null);
  const clip = useRef<Clip | null>(null);
  const drag = useRef<"" | "select" | "pick" | "fill">("");
  const pick = useRef<{ at: number; end: number; from: Place } | null>(null);
  const touched = useRef(false);

  const index = Math.min(tab, sheets.length - 1);
  const sheet = sheets[index];
  const area = areaOf(anchor, head);
  const calc = useMemo(() => new Calc(sheets), [sheets]);
  const place = (next: SheetData[]) => {
    now.current = next;
    setSheets(next);
  };
  const live = useLiveDoc(doc, apiKey, {
    read: () => write(now.current),
    apply: (content) => {
      place(read(content));
      setPast({ back: [], next: [] }); // going back would take the other person's change away
    },
    merge: (base, mine, theirs) => {
      const joined = mergeSheets(read(base), read(mine), read(theirs));
      return { content: write(joined.items), clash: joined.clash };
    },
  }, setTitle);

  const change = useCallback((next: SheetData[]) => {
    if (!may || next === now.current) return;
    const before = now.current;
    setPast((old) => ({ back: [...old.back.slice(-99), before], next: [] }));
    place(next);
    live.touch();
  }, [live.touch]);
  const travel = (way: "back" | "next") => {
    const from = past[way];
    if (!from.length) return;
    const other = way === "back" ? "next" : "back";
    const to = from[from.length - 1];
    setPast({ ...past, [way]: from.slice(0, -1), [other]: [...past[other], now.current] } as typeof past);
    place(to);
    live.touch();
  };
  const paint = (part: Partial<Cell>) => change(setCells(now.current, index, eachCell(area, () => part)));

  // ---------------------------------------------------------------- where things are

  const widths = useMemo(() => Array.from({ length: sheet.cols }, (_, col) => (sizing?.col === col ? sizing.width : sheet.widths[col] || WIDTH)), [sheet, sizing]);
  const lefts = useMemo(() => widths.reduce<number[]>((list, width) => [...list, list[list.length - 1] + width], [HEAD]), [widths]);
  const from = Math.max(0, Math.floor(view.top / ROW) - 6);
  const to = Math.min(sheet.rows, Math.ceil((view.top + view.height) / ROW) + 6);

  useLayoutEffect(() => {
    const node = box.current;
    if (!node) return;
    const measure = () => setView({ top: node.scrollTop, height: node.clientHeight });
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(node);
    return () => watch.disconnect();
  }, []);

  const reveal = (spot: Place) => {
    const node = box.current;
    if (!node) return;
    const [top, left] = [spot.row * ROW, lefts[spot.col] ?? 0];
    if (top < node.scrollTop) node.scrollTop = top;
    else if (top + ROW * 2 > node.scrollTop + node.clientHeight) node.scrollTop = top + ROW * 2 - node.clientHeight;
    if (left - HEAD < node.scrollLeft) node.scrollLeft = left - HEAD;
    else if (left + (widths[spot.col] || WIDTH) > node.scrollLeft + node.clientWidth) node.scrollLeft = left + (widths[spot.col] || WIDTH) - node.clientWidth;
  };
  const go = (spot: Place, stretch = false) => {
    const next = { row: clamp(spot.row, sheet.rows - 1), col: clamp(spot.col, sheet.cols - 1) };
    setHead(next);
    if (!stretch) setAnchor(next);
    reveal(next);
  };
  const select = (next: Area) => {
    setAnchor({ row: next.top, col: next.left });
    setHead({ row: next.bottom, col: next.right });
  };
  const openTab = (next: number) => {
    finish();
    setTab(next);
    setAnchor({ row: 0, col: 0 });
    setHead({ row: 0, col: 0 });
    if (box.current) box.current.scrollTop = 0;
  };

  // ---------------------------------------------------------------- typing

  const raw = sheet.cells[address(anchor.row, anchor.col)]?.v || "";
  const begin = (text: string, inBar = false) => {
    if (!may) return;
    pick.current = null;
    setHead(anchor);
    setEdit({ text, bar: inBar });
  };
  const finish = (step?: Place) => {
    if (edit) {
      const text = typed(edit.text.trimEnd());
      if (text !== raw) change(setCells(now.current, index, { [address(anchor.row, anchor.col)]: { v: text } }));
      setEdit(null);
      pick.current = null;
    }
    if (step) go({ row: anchor.row + step.row, col: anchor.col + step.col });
  };
  const cancel = () => {
    pick.current = null;
    setEdit(null);
  };
  useEffect(() => {
    if (edit?.bar || panel || renaming !== null || !touched.current) return;
    input.current?.focus({ preventScroll: true });
  }, [anchor, edit, tab]);

  const jump = (row: number, col: number): Place => {
    const filled = (spot: Place) => Boolean(sheet.cells[address(spot.row, spot.col)]?.v);
    const step = (spot: Place) => ({ row: spot.row + row, col: spot.col + col });
    const inside = (spot: Place) => spot.row >= 0 && spot.col >= 0 && spot.row < sheet.rows && spot.col < sheet.cols;
    let spot = head;
    const run = filled(spot) && inside(step(spot)) && filled(step(spot));
    while (inside(step(spot))) {
      if (run && !filled(step(spot))) break;
      spot = step(spot);
      if (!run && filled(spot)) break;
    }
    return spot;
  };

  const keys = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) return;
    const command = event.ctrlKey || event.metaKey;
    const key = event.key;
    if (edit) {
      if (key === "Escape") cancel();
      else if (key === "Enter" && !event.altKey) finish({ row: event.shiftKey ? -1 : 1, col: 0 });
      else if (key === "Tab") finish({ row: 0, col: event.shiftKey ? -1 : 1 });
      else return;
      event.preventDefault();
      return;
    }
    const arrows: Record<string, [number, number]> = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
    const letter = key.toLowerCase();
    if (arrows[key]) {
      const [row, col] = arrows[key];
      const base = event.shiftKey ? head : anchor;
      go(command ? jump(row, col) : { row: base.row + row, col: base.col + col }, event.shiftKey);
    } else if (key === "Enter") go({ row: anchor.row + (event.shiftKey ? -1 : 1), col: anchor.col });
    else if (key === "Tab") go({ row: anchor.row, col: anchor.col + (event.shiftKey ? -1 : 1) });
    else if (key === "PageDown" || key === "PageUp") go({ row: head.row + (key === "PageDown" ? 1 : -1) * Math.max(1, Math.floor(view.height / ROW) - 2), col: head.col }, event.shiftKey);
    else if (key === "Home") go({ row: command ? 0 : head.row, col: 0 }, event.shiftKey);
    else if (key === "End") go({ row: command ? (usedArea(sheet)?.bottom ?? 0) : head.row, col: usedArea(sheet)?.right ?? 0 }, event.shiftKey);
    else if (key === "F2") begin(raw);
    else if (key === "Delete" || key === "Backspace") paint({ v: "" });
    else if (command && letter === "z") travel(event.shiftKey ? "next" : "back");
    else if (command && letter === "y") travel("next");
    else if (command && letter === "b") paint({ b: sheet.cells[address(anchor.row, anchor.col)]?.b ? undefined : 1 });
    else if (command && letter === "i") paint({ i: sheet.cells[address(anchor.row, anchor.col)]?.i ? undefined : 1 });
    else if (command && letter === "a") select({ top: 0, left: 0, bottom: sheet.rows - 1, right: sheet.cols - 1 });
    else if (command && letter === "d") change(extend(now.current, index, { ...area, bottom: area.top }, area));
    else return; // letters go into the field, which starts the edit
    event.preventDefault();
  };

  // ---------------------------------------------------------------- clipboard

  const small = (wanted: Area): Area => {
    const used = usedArea(sheet) || { top: 0, left: 0, bottom: 0, right: 0 };
    return { ...wanted, bottom: Math.max(wanted.top, Math.min(wanted.bottom, used.bottom)), right: Math.max(wanted.left, Math.min(wanted.right, used.right)) };
  };
  const copy = (event: ClipboardEvent, cut: boolean) => {
    if (edit) return;
    event.preventDefault();
    const source = small(area);
    const text = toTsv(source, (row, col) => calc.text(index, row, col, lang));
    const cells: Record<string, Cell> = {};
    for (const key of Object.keys(eachCell(source, () => ({})))) if (sheet.cells[key]) cells[key] = sheet.cells[key];
    clip.current = { text, area: source, cells, index, cut };
    event.clipboardData.setData("text/plain", text);
  };
  const paste = (event: ClipboardEvent) => {
    if (edit) return;
    event.preventDefault();
    const text = event.clipboardData.getData("text/plain");
    const own = clip.current && clip.current.text.replace(/\r/g, "") === text.replace(/\r/g, "") ? clip.current : null;
    const rows = own ? null : fromTsv(text);
    const height = own ? own.area.bottom - own.area.top + 1 : rows!.length;
    const width = own ? own.area.right - own.area.left + 1 : Math.max(...rows!.map((row) => row.length));
    if (!text && !own) return;
    // A block fills a larger selection when it fits a whole number of times.
    const [tall, wide] = [area.bottom - area.top + 1, area.right - area.left + 1];
    const repeat = tall % height === 0 && wide % width === 0 && !own?.cut;
    const target = { top: area.top, left: area.left, bottom: Math.min(LIMIT.rows - 1, area.top + (repeat ? tall : height) - 1), right: Math.min(LIMIT.cols - 1, area.left + (repeat ? wide : width) - 1) };
    let next = now.current;
    if (own?.cut && next[own.index]) next = setCells(next, own.index, eachCell(own.area, () => EMPTY));
    next = setCells(next, index, eachCell(target, (_key, row, col) => {
      const [r, c] = [(row - target.top) % height, (col - target.left) % width];
      if (!own) return { v: typed(rows![r][c] ?? "") };
      const cell = own.cells[address(own.area.top + r, own.area.left + c)];
      const v = cell?.v?.[0] === "=" && !own.cut ? movedFormula(cell.v, row - own.area.top - r, col - own.area.left - c) : cell?.v || "";
      return { ...EMPTY, ...cell, v };
    }));
    if (own?.cut) clip.current = null;
    change(next);
    select(target);
  };

  // ---------------------------------------------------------------- mouse and touch

  const spotAt = (event: { clientX: number; clientY: number }): Place => {
    const frame = box.current!.getBoundingClientRect();
    const left = event.clientX - frame.left + box.current!.scrollLeft;
    const row = clamp(Math.floor((event.clientY - frame.top + box.current!.scrollTop - ROW) / ROW), sheet.rows - 1);
    let col = 0;
    while (col < sheet.cols - 1 && left >= lefts[col + 1]) col += 1;
    return { row, col };
  };
  /** While a formula waits for a value, a click writes the cell's name into it. */
  const pickInto = (from: Place, spot: Place) => {
    if (!edit || !pick.current) return;
    const name = areaName(areaOf(from, spot));
    const text = edit.text.slice(0, pick.current.at) + name + edit.text.slice(pick.current.end);
    pick.current = { at: pick.current.at, end: pick.current.at + name.length, from };
    setEdit({ ...edit, text });
    const caret = pick.current.end;
    window.requestAnimationFrame(() => (edit.bar ? bar.current : input.current)?.setSelectionRange(caret, caret));
  };
  const down = (event: PointerEvent<HTMLDivElement>) => {
    const target = event.target as HTMLElement;
    if (event.button || !target.closest(".docs-cells")) return;
    const spot = spotAt(event);
    if (edit) {
      if (target === input.current) return;
      const field = edit.bar ? bar.current : input.current;
      const caret = field?.selectionStart ?? edit.text.length;
      const before = edit.text.slice(0, caret);
      const again = pick.current?.end === caret;
      if (edit.text[0] === "=" && (again || /[=(,;+\-*/&<>^:]\s*$/.test(before))) {
        event.preventDefault();
        if (!again) pick.current = { at: caret, end: caret, from: spot };
        drag.current = "pick";
        pickInto(spot, spot);
        return;
      }
      finish();
    }
    if (event.pointerType !== "mouse") {
      // A finger scrolls. A tap picks a cell, and a second tap on it opens the keyboard.
      touched.current = false;
      return;
    }
    event.preventDefault();
    touched.current = true;
    if (target.classList.contains("docs-fill")) {
      drag.current = "fill";
      setFilling(area);
      return;
    }
    drag.current = "select";
    if (event.shiftKey) setHead(spot);
    else {
      setAnchor(spot);
      setHead(spot);
    }
    input.current?.focus({ preventScroll: true });
  };
  const tap = (event: React.MouseEvent<HTMLDivElement>) => {
    if (touched.current || !(event.target as HTMLElement).closest(".docs-cells") || edit) return;
    const spot = spotAt(event);
    if (spot.row === anchor.row && spot.col === anchor.col && area.top === area.bottom && area.left === area.right) {
      begin(raw);
      input.current?.focus({ preventScroll: true });
    } else {
      setAnchor(spot);
      setHead(spot);
    }
  };
  const latest = useRef({ move: (_event: globalThis.PointerEvent) => undefined as void, up: () => undefined as void });
  latest.current = {
    move: (event) => {
      if (!drag.current) return;
      const spot = spotAt(event);
      if (drag.current === "select") setHead(spot);
      else if (drag.current === "pick" && pick.current) pickInto(pick.current.from, spot);
      else if (drag.current === "fill") {
        const downward = spot.row - area.bottom >= (spot.col - area.right) / 3;
        setFilling(downward ? { ...area, bottom: Math.max(area.bottom, spot.row) } : { ...area, right: Math.max(area.right, spot.col) });
      }
      reveal(spot);
    },
    up: () => {
      if (drag.current === "fill" && filling) {
        change(extend(now.current, index, area, filling));
        select(filling);
      }
      setFilling(null);
      drag.current = "";
    },
  };
  useEffect(() => {
    const move = (event: globalThis.PointerEvent) => latest.current.move(event);
    const up = () => latest.current.up();
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
  }, []);

  const resize = (event: PointerEvent<HTMLElement>, col: number) => {
    event.preventDefault();
    event.stopPropagation();
    const [start, width, handle] = [event.clientX, widths[col], event.currentTarget];
    handle.setPointerCapture(event.pointerId);
    let last = width;
    const move = (at: globalThis.PointerEvent) => {
      last = Math.max(40, Math.min(600, width + at.clientX - start));
      setSizing({ col, width: last });
    };
    handle.addEventListener("pointermove", move);
    handle.addEventListener("pointerup", () => {
      handle.removeEventListener("pointermove", move);
      setSizing(null);
      if (last !== width) change(now.current.map((row, at) => (at === index ? { ...row, widths: { ...row.widths, [col]: Math.round(last) } } : row)));
    }, { once: true });
  };

  // ---------------------------------------------------------------- buttons

  const rows = area.bottom - area.top + 1;
  const cols = area.right - area.left + 1;
  const move = (axis: "row" | "col", at: number, count: number) => {
    finish();
    change(shift(now.current, index, axis, at, count));
    if (count < 0) go({ row: Math.min(area.top, sheet.rows + (axis === "row" ? count : 0) - 1), col: Math.min(area.left, sheet.cols + (axis === "col" ? count : 0) - 1) });
  };
  const sort = (downward: boolean) => {
    const used = usedArea(sheet);
    if (!used) return;
    // One cell stands for the whole table, sorted by its column.
    const whole = rows === 1 && cols === 1;
    const target = whole ? used : small(area);
    const by = whole ? anchor.col : anchor.col;
    if (by < target.left || by > target.right) return;
    const top = target.top + (hasHeader(calc, index, target) ? 1 : 0);
    // A total under the table stays there.
    let bottom = target.bottom;
    const closing = (row: number) => Array.from({ length: target.right - target.left + 1 }, (_, c) => sheet.cells[address(row, target.left + c)]?.v || "").some((value) => /^=\s*(SUM|AVERAGE)\(/i.test(value) || /^(tổng|total)\b/i.test(value));
    if (whole && bottom > top && closing(bottom)) bottom -= 1;
    change(sortArea(now.current, index, { ...target, top, bottom }, by, downward));
  };
  const sum = () => {
    let top = anchor.row;
    while (top > 0 && typeof calc.value(index, top - 1, anchor.col) === "number") top -= 1;
    const text = rows > 1 ? "" : top < anchor.row ? `=SUM(${areaName({ top, bottom: anchor.row - 1, left: anchor.col, right: anchor.col })})` : "=SUM()";
    if (rows > 1) {
      const below = area.bottom + 1;
      change(setCells(now.current, index, eachCell({ top: below, bottom: below, left: area.left, right: area.right }, (_key, _row, col) => ({ v: `=SUM(${areaName({ top: area.top, bottom: area.bottom, left: col, right: col })})`, b: 1 }))));
      go({ row: below, col: area.left });
      return;
    }
    touched.current = true;
    begin(text);
    if (text === "=SUM()") window.requestAnimationFrame(() => input.current?.setSelectionRange(5, 5));
  };

  const numbers = useMemo(() => {
    const list: number[] = [];
    let filled = 0;
    if (rows * cols > 1) {
      for (const key of Object.keys(sheet.cells)) {
        const [row, col] = readAddress(key) as [number, number];
        if (!within(area, row, col)) continue;
        const value = calc.value(index, row, col);
        if (value !== null) filled += 1;
        if (typeof value === "number") list.push(value);
      }
    }
    return { list, filled };
  }, [calc, index, area.top, area.left, area.bottom, area.right]);
  const added = numbers.list.reduce((all, value) => all + value, 0);
  const kind = cellFormat(sheet.cells[address(area.top, area.left)]);

  // ---------------------------------------------------------------- NARNA and files

  const applied = (changes: SheetChanges, on: SheetData[]) => {
    const at = Math.max(0, on.findIndex((row) => row.name === changes.sheet));
    const cells = Object.fromEntries(Object.entries(changes.cells).map(([key, cell]) => [key, { ...cell, v: typed(cell.v) } as Partial<Cell>]));
    return { at, next: setCells(on, at, cells) };
  };
  const proposal = (changes: SheetChanges) => {
    const { at, next } = applied(changes, sheets);
    const after = new Calc(next);
    const list = Object.keys(changes.cells);
    const bad = list.filter((key) => isFail(after.value(at, ...(readAddress(key) as [number, number])))).length;
    return (
      <>
        {changes.note && <p>{changes.note}</p>}
        <p className="docs-hint">{put(x.onSheet, sheets[at].name)} · {put(x.cells, list.length)}</p>
        <ul className="docs-changes">
          {list.slice(0, 14).map((key) => {
            const spot = readAddress(key) as [number, number];
            const { v } = changes.cells[key];
            return <li key={key}><b>{key}</b> <span>{v ? after.text(at, ...spot, lang) : x.cleared}</span>{v[0] === "=" && <code>{v}</code>}</li>;
          })}
        </ul>
        {list.length > 14 && <p className="docs-hint">{put(x.moreCells, list.length - 14)}</p>}
        {bad > 0 && <p className="docs-bad">{put(x.badCells, bad)}</p>}
      </>
    );
  };
  const printed = () =>
    sheets.flatMap((row, at) => {
      const used = usedArea(row);
      if (!used) return [];
      const each = <T,>(get: (r: number, c: number) => T) => Array.from({ length: used.bottom + 1 }, (_, r) => Array.from({ length: used.right + 1 }, (_, c) => get(r, c)));
      return [{ name: row.name, rows: each((r, c) => calc.text(at, r, c, lang)), right: each((r, c) => typeof calc.value(at, r, c) === "number") }];
    });
  const name = title || x.untitledSheet;
  const files = [
    { label: x.fileExcel, get: () => downloadDoc(apiKey, { id: doc.id, title: name }, "xlsx") },
    { label: x.filePdf, get: () => downloadDoc(apiKey, { id: doc.id, title: name }, "pdf", printed()) },
    { label: x.fileCsv, get: async () => saveBlob(new Blob([toCsv({ ...(usedArea(sheet) || { bottom: 0, right: 0 }), top: 0, left: 0 }, (row, col) => { const value = calc.value(index, row, col); return typeof value === "number" && cellFormat(sheet.cells[address(row, col)]) !== "date" ? String(value) : calc.text(index, row, col, lang); })], { type: "text/csv;charset=utf-8" }), `${name}.csv`) },
  ];
  const formats: Array<[string, string]> = [["", x.fAuto], ["number", x.fNumber], ["vnd", x.fVnd], ["usd", x.fUsd], ["percent", x.fPercent], ["date", x.fDate], ["text", x.fText]];
  const button = (label: string, text: React.ReactNode, act: () => void, on = false, off = false) => (
    <button type="button" key={label} title={label} aria-label={label} aria-pressed={on} disabled={off} onMouseDown={(event) => event.preventDefault()} onClick={act}>{text}</button>
  );
  const style = sheet.cells[address(anchor.row, anchor.col)] || {};
  const shownArea = filling || area;

  return (
    <div className="docs-editor">
      <DocHead doc={doc} title={title} onTitle={setTitle} apiKey={apiKey} live={live} panel={panel} onPanel={(next) => { finish(); setPanel(next); }} files={files} />
      {may && <div className="docs-tools" role="toolbar" aria-label={x.toolbar}>
        {button(x.undo, "↶", () => travel("back"), false, !past.back.length)}
        {button(x.redo, "↷", () => travel("next"), false, !past.next.length)}
        <Menu label={<>{formats.find(([id]) => id === (style.f || ""))?.[1]} ▾</>} title={x.format}>
          {formats.map(([id, label]) => <Item key={id} on={(style.f || "") === id} onClick={() => paint({ f: id })}>{label}</Item>)}
        </Menu>
        {button(x.bold, <b>B</b>, () => paint({ b: style.b ? undefined : 1 }), Boolean(style.b))}
        {button(x.italic, <i>I</i>, () => paint({ i: style.i ? undefined : 1 }), Boolean(style.i))}
        <Menu label={<span className="docs-swatch" style={{ background: style.bg }} />} title={x.fillColor}>
          <Item onClick={() => paint({ bg: "" })}>{x.noColor}</Item>
          <div className="docs-colors">{COLORS.map((color) => <button key={color} type="button" role="menuitem" aria-label={`${x.fillColor} ${color}`} style={{ background: color }} onClick={() => paint({ bg: color })} />)}</div>
        </Menu>
        <Menu label="≡ ▾" title={`${x.left}, ${x.center}, ${x.right}`}>
          {(["left", "center", "right"] as const).map((side) => <Item key={side} on={style.a === side} onClick={() => paint({ a: style.a === side ? "" : side })}>{x[side]}</Item>)}
        </Menu>
        {button(x.sum, "Σ", sum)}
        {button(x.sortUp, "A↓", () => sort(false))}
        {button(x.sortDown, "Z↓", () => sort(true))}
        <Menu label={<>{x.rowsCols} ▾</>} title={x.rowsCols}>
          <Item onClick={() => move("row", area.top, 1)}>{x.rowAbove}</Item>
          <Item onClick={() => move("row", area.bottom + 1, 1)}>{x.rowBelow}</Item>
          <Item onClick={() => move("row", area.top, -rows)}>{x.rowDrop}</Item>
          <Item onClick={() => move("col", area.left, 1)}>{x.colLeft}</Item>
          <Item onClick={() => move("col", area.right + 1, 1)}>{x.colRight}</Item>
          <Item onClick={() => move("col", area.left, -cols)}>{x.colDrop}</Item>
        </Menu>
      </div>}
      <div className="docs-bar">
        <span aria-label={x.cellAt}>{areaName(area)}</span>
        <input ref={bar} value={edit ? edit.text : raw} aria-label={x.formula} readOnly={!may} spellCheck={false}
          onFocus={() => { if (!edit) begin(raw, true); }}
          onChange={(event) => { pick.current = null; setEdit({ text: event.target.value, bar: true }); }}
          onBlur={() => { if (edit?.bar && !drag.current) finish(); }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "Enter") { touched.current = window.matchMedia("(pointer: fine)").matches; finish({ row: 1, col: 0 }); if (!touched.current) event.currentTarget.blur(); }
            else if (event.key === "Escape") { cancel(); event.currentTarget.blur(); }
          }} />
      </div>
      <div className="docs-body">
        <div className="docs-sheet">
          <div className="docs-grid" ref={box} role="grid" aria-label={x.grid} aria-rowcount={sheet.rows} aria-colcount={sheet.cols}
            onScroll={(event) => setView({ top: event.currentTarget.scrollTop, height: event.currentTarget.clientHeight })} onPointerDown={down} onClick={tap}
            onDoubleClick={(event) => { if (touched.current && !edit && (event.target as HTMLElement).closest(".docs-cells")) begin(raw); }}>
            <div className="docs-cols" style={{ width: lefts[sheet.cols] }}>
              <button type="button" className="docs-corner" aria-label="A1" onClick={() => select({ top: 0, left: 0, bottom: sheet.rows - 1, right: sheet.cols - 1 })} />
              {widths.map((width, col) => (
                <div key={col} role="columnheader" className={col >= area.left && col <= area.right ? "is-on" : undefined} style={{ width }}
                  onPointerDown={(event) => { finish(); touched.current = event.pointerType === "mouse"; setHead({ row: sheet.rows - 1, col }); setAnchor({ row: 0, col: event.shiftKey ? anchor.col : col }); }}>
                  {columnName(col)}<i onPointerDown={(event) => resize(event, col)} />
                </div>
              ))}
            </div>
            <div className="docs-cells" style={{ width: lefts[sheet.cols], height: sheet.rows * ROW }}>
              {Array.from({ length: Math.max(0, to - from) }, (_, at) => from + at).map((row) => (
                <div key={row} role="row" aria-rowindex={row + 1} className="docs-line" style={{ top: row * ROW }}>
                  <div role="rowheader" className={`docs-num${row >= area.top && row <= area.bottom ? " is-on" : ""}`}
                    onPointerDown={(event) => { event.stopPropagation(); finish(); touched.current = event.pointerType === "mouse"; setHead({ row, col: sheet.cols - 1 }); setAnchor({ row: event.shiftKey ? anchor.row : row, col: 0 }); }}>{row + 1}</div>
                  {widths.map((width, col) => {
                    const cell = sheet.cells[address(row, col)];
                    const value = cell?.v ? calc.value(index, row, col) : null;
                    const text = cell?.v ? show(value, cellFormat(cell), lang) : "";
                    const side = cell?.a || (typeof value === "number" ? "right" : undefined);
                    return (
                      <div key={col} role="gridcell" aria-selected={within(shownArea, row, col)} title={text.length * 7.5 > width ? text : undefined}
                        className={`${within(shownArea, row, col) ? "is-on" : ""}${isFail(value) ? " is-bad" : ""}${cell?.bg ? " is-filled" : ""}`}
                        style={{ width, textAlign: side as "left", fontWeight: cell?.b ? 700 : undefined, fontStyle: cell?.i ? "italic" : undefined, background: cell?.bg }}>{text}</div>
                    );
                  })}
                </div>
              ))}
              <div className="docs-area" style={{ top: shownArea.top * ROW, left: lefts[shownArea.left], width: lefts[shownArea.right + 1] - lefts[shownArea.left], height: (shownArea.bottom - shownArea.top + 1) * ROW }}>
                {may && !edit && <span className="docs-fill" />}
              </div>
              <textarea ref={input} className={`docs-input${edit && !edit.bar ? " is-open" : ""}`} rows={1} spellCheck={false} autoCapitalize="off" autoCorrect="off" autoComplete="off" aria-label={`${x.cellAt} ${address(anchor.row, anchor.col)}`}
                style={{ top: anchor.row * ROW, left: lefts[anchor.col], width: Math.max(widths[anchor.col] || WIDTH, edit ? Math.min(420, edit.text.length * 8.5 + 24) : 0) }}
                value={edit && !edit.bar ? edit.text : ""}
                readOnly={!may} onChange={(event) => { pick.current = null; setEdit({ text: event.target.value, bar: false }); }}
                onKeyDown={keys} onCopy={(event) => copy(event, false)} onCut={(event) => copy(event, true)} onPaste={paste}
                onBlur={() => { if (edit && !edit.bar && !drag.current) finish(); }} />
            </div>
          </div>
          <footer className="docs-foot">
            <div className="docs-tabs" role="tablist">
              {sheets.map((row, at) => (renaming !== null && at === index ? (
                <input key={at} autoFocus value={renaming} maxLength={26} aria-label={x.renameSheet} onChange={(event) => setRenaming(event.target.value)}
                  onBlur={() => { if (renaming.trim()) change(renameSheet(now.current, index, renaming)); setRenaming(null); }}
                  onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur(); if (event.key === "Escape") setRenaming(null); }} />
              ) : (
                <button key={at} type="button" role="tab" aria-selected={at === index} onClick={() => openTab(at)} onDoubleClick={() => { if (may) setRenaming(row.name); }}>{row.name}</button>
              )))}
              {may && sheets.length < LIMIT.sheets && <button type="button" aria-label={x.addSheet} title={x.addSheet} onClick={() => { change([...now.current, newSheet(now.current)]); openTab(sheets.length); }}>+</button>}
              {may && <Menu label="⋯" title={x.more} className="is-up">
                <Item onClick={() => setRenaming(sheet.name)}>{x.renameSheet}</Item>
                {sheets.length > 1 && <Item onClick={() => { change(now.current.filter((_, at) => at !== index)); openTab(Math.max(0, index - 1)); }}>{x.dropSheet}</Item>}
              </Menu>}
            </div>
            {numbers.filled > 1 && (
              <p className="docs-sums">
                {numbers.list.length > 0 && <><span>{x.total}: <b>{show(added, kind === "date" ? undefined : kind || "number", lang)}</b></span><span>{x.average}: <b>{show(added / numbers.list.length, kind === "vnd" ? "vnd" : kind === "percent" ? "percent" : "number", lang)}</b></span></>}
                <span>{x.count}: <b>{numbers.filled}</b></span>
              </p>
            )}
          </footer>
        </div>
        {panel === "ask" && (
          <AskPanel<SheetChanges> first={first} hint={x.askSheetHint} onClose={() => setPanel("")} show={proposal}
            about={rows * cols > 1 ? <p className="docs-hint">{x.selected}: {areaName(area)}</p> : null}
            ask={async (instruction) => {
              await live.save();
              const out = await askDoc(apiKey, doc.id, { instruction, sheet: sheet.name, selection: rows * cols > 1 ? areaName(small(area)) : undefined });
              return out.changes!;
            }}
            use={(changes) => live.changeByNarna(() => {
              const { at, next } = applied(changes, now.current);
              change(next);
              setTab(at);
              if (!title && changes.title) {
                setTitle(changes.title);
                saveDoc(apiKey, doc.id, { title: changes.title }).catch(() => undefined);
              }
              if (window.innerWidth < 900) setPanel("");
            })} />
        )}
        {panel === "people" && <PeoplePanel doc={doc} apiKey={apiKey} onClose={() => setPanel("")} />}
        {panel === "notes" && <NotesPanel doc={doc} apiKey={apiKey} spot={`${sheet.name} ${areaName(area)}`} onClose={() => setPanel("")} />}
        {panel === "versions" && <VersionsPanel doc={doc} apiKey={apiKey} live={live} show={(content) => <SheetView content={content} />} onClose={() => setPanel("")} />}
      </div>
    </div>
  );
}

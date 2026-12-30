import { describe, expect, it } from "vitest";
import { Calc, type Cell, type SheetData } from "./formula";
import { mergeBlocks, mergeSheets } from "./merge";
import { extend, fromTsv, hasHeader, renameSheet, setCells, shift, sortArea, toCsv, toTsv, typed, usedArea } from "./sheetOps";

const sheet = (cells: Record<string, string>, name = "S"): SheetData => ({ name, rows: 20, cols: 10, widths: {}, tick: 0, cells: Object.fromEntries(Object.entries(cells).map(([key, v]) => [key, { v } as Cell])) });
const values = (data: SheetData) => Object.fromEntries(Object.entries(data.cells).map(([key, cell]) => [key, cell.v]));
const SALES = sheet({ A1: "Món", B1: "Giá", C1: "SL", D1: "Tiền", A2: "Áo", B2: "120.000", C2: "3", D2: "=B2*C2", A3: "Quần", B3: "200.000", C3: "1", D3: "=B3*C3", D4: "=SUM(D2:D3)" });

describe("sheet changes", () => {
  it("adds and removes rows with their formulas", () => {
    const more = shift([SALES, sheet({ A1: "=S!D4" }, "T")], 0, "row", 2, 1);
    expect(more[0].cells.D4.v).toBe("=B4*C4");
    expect(more[0].cells.D5.v).toBe("=SUM(D2:D4)");
    expect(more[1].cells.A1.v).toBe("=S!D5");
    expect(new Calc(more).value(1, 0, 0)).toBe(560000);
    const less = shift([SALES], 0, "row", 1, -1)[0];
    expect(values(less)).toMatchObject({ A2: "Quần", D2: "=B2*C2", D3: "=SUM(D2:D2)" });
    expect(shift([sheet({})], 0, "row", 0, -20)).toEqual([sheet({})]);
  });
  it("sorts rows and keeps each formula on its row", () => {
    const area = { top: 1, left: 0, bottom: 2, right: 3 };
    const out = sortArea([SALES], 0, area, 1, true)[0];
    expect(values(out)).toMatchObject({ A2: "Quần", D2: "=B2*C2", A3: "Áo", D3: "=B3*C3" });
    expect(hasHeader(new Calc([SALES]), 0, { ...area, top: 0 })).toBe(true);
  });
  it("fills down, clears, and follows a new name", () => {
    const filled = extend(setCells([SALES], 0, { E2: { v: "=D2*10%", f: "vnd" }, F1: { v: "2" }, F2: { v: "4" }, G1: { v: "30/12/2026" }, G2: { v: "31/12/2026" } }), 0, { top: 1, left: 4, bottom: 1, right: 4 }, { top: 1, left: 4, bottom: 2, right: 4 });
    const run = extend(filled, 0, { top: 0, left: 5, bottom: 1, right: 6 }, { top: 0, left: 5, bottom: 3, right: 6 })[0].cells;
    expect([run.F3.v, run.F4.v, run.G3.v]).toEqual(["6", "8", "01/01/2027"]);
    expect(filled[0].cells.E3).toEqual({ v: "=D3*10%", f: "vnd" });
    expect(setCells(filled, 0, { E3: { v: "", f: "" } })[0].cells.E3).toBeUndefined();
    expect(renameSheet([SALES, sheet({ A1: "=S!D4" }, "T")], 0, "Quý/1")[1].cells.A1.v).toBe("='Quý 1'!D4");
    expect(usedArea(SALES)).toEqual({ top: 0, left: 0, bottom: 3, right: 3 });
    expect(typed('=IF(A1>1;"a;b";2)')).toBe('=IF(A1>1,"a;b",2)');
  });
  it("copies to and from other spreadsheets", () => {
    const text = toTsv({ top: 0, left: 0, bottom: 1, right: 1 }, (row, col) => [["a\tb", 'c"d'], ["", "x\ny"]][row][col]);
    expect(fromTsv(text)).toEqual([["a\tb", 'c"d'], ["", "x\ny"]]);
    expect(fromTsv("1\t2\r\n3\t\r\n")).toEqual([["1", "2"], ["3", ""]]);
    expect(toCsv({ top: 0, left: 0, bottom: 0, right: 2 }, (_row, col) => ["=1+1", "-5", "a,b"][col])).toBe('\ufeff\'=1+1,-5,"a,b"\r\n');
  });
});

describe("two people at once", () => {
  const base = ["a", "b", "c", "d"];
  it.each([
    [["a", "B", "c", "d"], ["a", "b", "c", "D"], ["a", "B", "c", "D"], false],
    [["a", "x", "b", "c", "d"], ["a", "b", "c", "d", "y"], ["a", "x", "b", "c", "d", "y"], false],
    [["a", "B", "c", "d"], ["a", "b2", "c", "d"], ["a", "B", "c", "d"], true],
    [["a", "c", "d"], ["a", "b", "c", "D"], ["a", "c", "D"], false],
    [["a", "b", "c", "d", "m"], ["a", "b", "c", "d", "t"], ["a", "b", "c", "d", "t", "m"], false],
    [["a", "B", "c", "d"], ["a", "b", "C", "d"], ["a", "B", "C", "d"], false],
    [["A", "b", "c", "d"], ["A", "b", "c", "d"], ["A", "b", "c", "d"], false],
    [["d"], ["a", "b", "x", "c", "d"], ["d"], true],
    [[], base, [], false],
  ])("%j with %j", (mine, theirs, items, clash) => expect(mergeBlocks(base, mine, theirs)).toEqual({ items, clash }));

  it("joins cells, and keeps mine where both changed one", () => {
    const start = [SALES];
    const mine = setCells(start, 0, { A2: { v: "Áo thun" }, F1: { v: "tôi" } });
    const theirs = setCells(start, 0, { C2: { v: "5" }, A3: { v: "" } });
    const joined = mergeSheets(start, mine, theirs);
    expect(joined.clash).toBe(false);
    expect(values(joined.items[0])).toMatchObject({ A2: "Áo thun", C2: "5", F1: "tôi" });
    expect(joined.items[0].cells.A3).toBeUndefined();
    const both = mergeSheets(start, mine, setCells(start, 0, { A2: { v: "Khác" } }));
    expect([both.clash, both.items[0].cells.A2.v]).toEqual([true, "Áo thun"]);
    const swapped = [{ ...SALES, cells: { ...SALES.cells, A1: { b: 1, v: "Món" } as Cell, A2: { v: "Áo" } } }];
    const bold = [{ ...SALES, cells: { ...SALES.cells, A1: { v: "Món", b: 1 } as Cell } }];
    expect(mergeSheets(bold, setCells(bold, 0, { A1: { v: "Tên" } }), setCells(swapped, 0, { C2: { v: "9" } })).clash).toBe(false);
    expect(mergeSheets(start, mine, shift(start, 0, "row", 0, 1)).clash).toBe(true);
    expect(mergeSheets(start, start, shift(start, 0, "row", 0, 1)).clash).toBe(false);
  });
});

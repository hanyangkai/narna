import { describe, expect, it } from "vitest";
import importCode from "../../../../backend/app/live_docs_import.py?raw";
import { Calc, type Cell, type SheetData, dateNumber, isFail, FUNCTION_NAMES, movedFormula, readTyped, renamedFormula, shiftedFormula, show } from "./formula";

function sheet(name: string, cells: Record<string, string>): SheetData {
  return { name, rows: 100, cols: 26, widths: {}, tick: 0, cells: Object.fromEntries(Object.entries(cells).map(([key, v]) => [key, { v } as Cell])) };
}
const DATA = sheet("Bán hàng", {
  A1: "Món", B1: "Giá", C1: "SL", A2: "Áo thun", B2: "120.000", C2: "3", A3: "Quần", B3: "200000", C3: "1", A4: "Áo khoác", B4: "350.000đ", C4: "2",
  E1: "0901234567", E2: "10%", E3: "25/12/2026", E4: "",
});
function run(formula: string, more: Record<string, string> = {}) {
  const main = { ...DATA, cells: { ...DATA.cells, ...sheet("", { Z1: formula, ...more }).cells } };
  const value = new Calc([main, sheet("Chi phí", { A1: "5", A2: "7" })]).value(0, 0, 25);
  return isFail(value) ? value.error : value;
}

describe("typed values", () => {
  it("reads numbers the way Vietnamese and English write them", () => {
    expect(["1.200.000", "1,200,000", "12,5", "12.5", "50.000đ", "10%", "-3"].map((raw) => readTyped(raw).value)).toEqual([1200000, 1200000, 12.5, 12.5, 50000, 0.1, -3]);
    expect(readTyped("0901234567").value).toBe("0901234567");
    expect(readTyped("31/02/2026").value).toBe("31/02/2026");
    expect(readTyped("01/01/1900").value).toBe(2);
  });
  it("shows them back", () => {
    expect(show(1200000, "vnd", "vi")).toBe("1.200.000 ₫");
    expect(show(0.125, "percent", "vi")).toBe("12,5%");
    expect(show(dateNumber(2026, 12, 25), "date", "vi")).toBe("25/12/2026");
    expect(show(0.1 + 0.2, undefined, "en")).toBe("0.3");
  });
});

describe("formulas", () => {
  it.each([
    ["=1+2*3^2", 19], ["=-2^2", 4], ["=(1+2)*3", 9], ["=10%*200", 20], ["=10-3-2", 5], ["=2^3^2", 64], ['="a"&1', "a1"], ["=1<>2", true],
    ["=SUM(B2:B4)", 670000], ["=SUM(B2;C2)", 120003], ["=SUMPRODUCT(B2:B4,C2:C4)", 1260000], ["=AVERAGE(C2:C4)", 2], ["=MAX(B:B)", 350000], ["=SUM('Chi phí'!$A:A)", 12],
    ['=COUNTIF(A2:A4,"Áo*")', 2], ['=SUMIF(A2:A4,"Áo*",B2:B4)', 470000], ['=SUMIFS(B2:B4,A2:A4,"áo*",C2:C4,">2")', 120000], ["=COUNTA(A1:A9)", 4],
    ['=IF(C2>2,"nhiều","ít")', "nhiều"], ["=IF(1=1,5,1/0)", 5], ["=IFERROR(1/0,0)", 0], ['=IFS(C3>5,"a",C3>0,"b")', "b"],
    ['=VLOOKUP("quần",A2:C4,2,FALSE)', 200000], ['=VLOOKUP("mũ",A2:C4,2,FALSE)', "#N/A"], ['=INDEX(B2:B4,MATCH("Quần",A2:A4,0))', 200000], ['=XLOOKUP("mũ",A2:A4,B2:B4,"không có")', "không có"],
    ["=ROUND(1.005,2)", 1.01], ["=ROUND(-2.5,0)", -3], ["=ROUNDUP(1201,-2)", 1300], ["=MOD(-3,5)", 2], ["=MIN(E4:E9)", 0], ["=E3+7", dateNumber(2027, 1, 1)], ["=YEAR(E3)", 2026],
    ["='Chi phí'!A1+SUM('Chi phí'!A1:A2)", 17], ["=Lạ!A1", "#REF!"], ["=1/0", "#DIV/0!"], ["=A2+1", "#VALUE!"], ["=NOPE(1)", "#NAME?"], ["=1+", "#ERROR!"], ["=constructor(1)", "#NAME?"],
    ['=LEFT("Hà Nội",2)&"-"&LEN("áo")', "Hà-2"], ["=Z1+1", "#CIRC!"], ["=SUM(Z1:Z2)", "#CIRC!"], ["=EOMONTH(DATE(2026,1,15),1)", dateNumber(2026, 2, 28)], ["=E4", 0],
  ])("%s", (formula, value) => expect(run(formula)).toBe(value));

  it("follows a long chain of cells", () => {
    const chain = Object.fromEntries(Array.from({ length: 1900 }, (_, index) => [`Y${index + 1}`, index ? `=Y${index}+1` : "1"]));
    expect(run("=Y1900", chain)).toBe(1900);
  });
});

describe("moving references", () => {
  it("copies relative and fixed references", () => {
    expect(movedFormula("=B2*$C$1+SUM(A$1:A2)", 1, 1)).toBe("=C3*$C$1+SUM(B$1:B3)");
    expect(movedFormula('=A1&"A1"', 1, 0)).toBe('=A2&"A1"');
    expect(movedFormula("=SUM(B:$C)", 5, 1)).toBe("=SUM(C:$C)");
    expect(movedFormula("=A1", -1, 0)).toBe("=#REF!");
  });
  it("keeps formulas right when rows come and go", () => {
    expect(shiftedFormula("=SUM(B2:B4)+B1", "S", "S", "row", 2, 1)).toBe("=SUM(B2:B5)+B1");
    expect(shiftedFormula("=SUM(B2:B4)", "S", "S", "row", 3, -1)).toBe("=SUM(B2:B3)");
    expect(shiftedFormula("=SUM(B2:B4)", "S", "S", "row", 1, -1)).toBe("=SUM(B2:B3)");
    expect(shiftedFormula("=B3*2", "S", "S", "row", 2, -1)).toBe("=#REF!*2");
    expect(shiftedFormula("=B3+'Chi phí'!B3:B4", "S", "chi phí", "row", 0, 1)).toBe("=B3+'Chi phí'!B4:B5");
    expect(shiftedFormula("=SUM(B:B)", "S", "S", "row", 0, -1)).toBe("=SUM(B:B)");
    expect(shiftedFormula("=SUM(B:D)", "S", "S", "col", 2, 1)).toBe("=SUM(B:E)");
    expect(shiftedFormula("=C1", "S", "S", "col", 1, -1)).toBe("=B1");
  });
  it("follows a new sheet name", () => {
    expect(renamedFormula('=Sheet1!A1&"Sheet1!A1"', "Sheet1", "Quý 1")).toBe("='Quý 1'!A1&\"Sheet1!A1\"");
  });
});

describe("an uploaded Excel file", () => {
  it("keeps the formulas that the sheet can compute", () => {
    const listed = importCode.split("FUNCTIONS = set(")[1].split(").split()")[0].match(/[A-Z]{2,}/g) || [];
    expect([...listed].sort()).toEqual([...FUNCTION_NAMES].sort());
  });
  it("reads the numbers as they were in the file", () => {
    expect(["0.1250", "1234.5", "12000000", "8500000.5", "-0.5"].map((text) => readTyped(text).value)).toEqual([0.125, 1234.5, 12000000, 8500000.5, -0.5]);
    expect(readTyped("12.5%").value).toBeCloseTo(0.125);
  });
});

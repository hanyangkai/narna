import { describe, expect, it } from "vitest";
import { dashboardOps, dashboardSlides, figureOf, parseTable, readCell, sourceFrom } from "./data";
import { chartOps, itemOps, pageOps, route, short, ticks, wrap } from "./draw";
import { pdfOf } from "./exporting";
import { copied, together, without, WORDS, type Chart, type DashDoc, type Item, type LineItem, type Theme, type Widget } from "./model";

const theme: Theme = { bg: "#ffffff", ink: "#12242c", muted: "#56676f", accent: "#0b3444", soft: "#e8f4f6", on: "#ffffff", line: "#d3dfe3" };
const box = (id: string, x: number, y: number, more: object = {}): Item => ({ id, type: "shape", shape: "rect", ...WORDS, x, y, w: 100, h: 50, fill: "$soft", stroke: "none", width: 0, ...more }) as Item;
const line = (from?: string, to?: string): LineItem => ({ id: "l", type: "line", x1: 0, y1: 0, x2: 10, y2: 10, from, to, color: "$ink", width: 2, dash: false, head: "end", text: "" });

describe("board items", () => {
  it("joins lines to the sides of their items", () => {
    const items = [box("a", 0, 0), box("b", 300, 200)];
    const find = (id: string) => items.find((item) => item.id === id);
    expect(route(line("a", "b"), find)).toEqual([[100, 25], [200, 25], [200, 225], [300, 225]]);
    expect(route(line(), find)).toEqual([[0, 0], [10, 10]]);
  });

  it("keeps a copy joined to the copied items, not to the first ones", () => {
    const made = copied([box("a", 0, 0), box("b", 300, 0), line("a", "b")], 5, 5);
    const joined = made[2] as LineItem;
    expect([joined.from, joined.to]).toEqual([made[0].id, made[1].id]);
    expect(made[0].id).not.toBe("a");
    expect((copied([line("a", "b")], 0, 0)[0] as LineItem).from).toBeUndefined();
  });

  it("leaves a line where it was when its item goes", () => {
    const items = [box("a", 0, 0), box("b", 300, 0), line("a", "b")];
    const left = without(items, new Set(["b"]), (row) => route(row, (id) => items.find((item) => item.id === id)));
    expect(left[1]).toMatchObject({ from: "a", to: undefined, x2: 300, y2: 25 });
  });

  it("moves what lies in a section and in a group", () => {
    const frame = { id: "f", type: "frame", x: 0, y: 0, w: 400, h: 200, text: "", fill: "none" } as Item;
    const items = [frame, box("in", 10, 10, { group: "g" }), box("out", 900, 900, { group: "g" }), box("far", 700, 0)];
    expect([...together(items, new Set(["f"]))].sort()).toEqual(["f", "in", "out"]);
  });

  it("breaks long text, bullets and words that are wider than the box", () => {
    expect(wrap("một hai ba bốn năm", 10, 40).length).toBeGreaterThan(1);
    expect(wrap("- ý một\n- ý hai", 10, 400).map((row) => row.bullet)).toEqual([true, true]);
    expect(wrap("x".repeat(100), 10, 100).every((row) => row.s.length <= 20)).toBe(true);
    expect(itemOps(box("a", 0, 0, { text: "Xin chào" }), theme, "#ffffff", () => undefined, "vi").some((op) => op.k === "text" && op.s.includes("Xin"))).toBe(true);
  });
});

describe("charts", () => {
  const chart = (type: Chart["type"], values: Array<number | null>): Chart => ({ type, labels: values.map((_, n) => `T${n}`), series: [{ name: "Doanh thu", values }], unit: "đ" });

  it("picks round steps", () => {
    expect(ticks(0, 97)).toEqual([0, 25, 50, 75, 100]);
    expect(ticks(-20, 80)[0]).toBeLessThanOrEqual(-20);
    expect(ticks(0, 0).length).toBeGreaterThan(1);
  });

  it.each(["bar", "hbar", "line", "area", "donut"] as const)("draws %s without broken numbers, whatever the data", (type) => {
    for (const values of [[1, 2, 3], [5], [0, 0], [null, 4, null], [-5, 10], [1e9, 2e9], Array.from({ length: 60 }, (_, n) => n)]) {
      const { ops } = chartOps(chart(type, values), { x: 0, y: 0, w: 400, h: 240 }, 13, theme, "#ffffff", "vi");
      expect(JSON.stringify(ops)).not.toMatch(/NaN|Infinity|null/);
      expect(ops.map((op) => (op.k === "path" ? op.d : "")).join("")).not.toMatch(/NaN|Infinity/);
    }
  });

  it("gathers small parts of a donut and never repeats a color", () => {
    const { ops } = chartOps(chart("donut", [9, 8, 7, 6, 5, 4, 3, 2]), { x: 0, y: 0, w: 600, h: 260 }, 13, theme, "#ffffff", "vi");
    expect(ops.some((op) => op.k === "text" && op.s === "Khác")).toBe(true);
    const slices = ops.filter((op) => op.k === "path" && op.stroke);
    expect(new Set(slices.map((op) => op.k === "path" && op.fill)).size).toBe(slices.length);
  });

  it("shortens large numbers", () => {
    expect(short(1_250_000_000, "vi", "đ")).toBe("1,3 tỷ đ");
    expect(short(2_500_000, "en", "$")).toBe("$2.5M");
  });
});

describe("dashboard figures", () => {
  it("reads pasted tables and Vietnamese numbers", () => {
    expect(parseTable("Tháng\tDoanh thu\nT1\t1.200.000")).toEqual([["Tháng", "Doanh thu"], ["T1", "1.200.000"]]);
    expect(parseTable('a,b\n"x, y","say ""hi"""')).toEqual([["a", "b"], ["x, y", 'say "hi"']]);
    expect(parseTable("| a | b |\n|---|---|\n| 1 | 2 |")).toEqual([["a", "b"], ["1", "2"]]);
    expect(["1.200.000", "1,200,000 đ", "12,5", "45%", "0901234567", "T1", "-3"].map(readCell)).toEqual([1200000, 1200000, 12.5, 45, "0901234567", "T1", -3]);
  });

  const source = sourceFrom("Bán", [["Kênh", "Tiền"], ["A", "10"], ["B", "30"], ["A", "5"]])!;
  const widget = (more: Partial<Widget>): Widget => ({ id: "w", type: "bar", title: "Bán", span: 6, source: source.id, label: "Kênh", values: ["Tiền"], math: "sum", order: "high", ...more });

  it("adds rows with the same name, sorts, and counts", () => {
    expect(figureOf(widget({}), [source])).toMatchObject({ chart: { labels: ["B", "A"], series: [{ values: [30, 15] }] } });
    expect(figureOf(widget({ math: "count" }), [source])).toMatchObject({ chart: { labels: ["A", "B"], series: [{ values: [2, 1] }] } });
    expect(figureOf(widget({ type: "kpi", math: "last" }), [source])).toMatchObject({ value: 5, before: 30 });
    expect(figureOf(widget({ values: ["gone"] }), [source]).state).toBe("missing");
    expect(figureOf(widget({}), []).state).toBe("missing");
  });

  it("makes a picture and slides of the same figures", () => {
    const doc: DashDoc = { v: 1, theme, sources: [source], widgets: [widget({ type: "kpi", span: 3 }), widget({}), widget({ type: "table", span: 12, values: [] }), widget({ type: "text", text: "Ghi chú" })] };
    const made = dashboardOps("Bán hàng", doc, [source], "vi", "hôm nay");
    expect(made.h).toBeGreaterThan(500);
    const slides = dashboardSlides("Bán hàng", doc, [source], "vi", "hôm nay");
    expect(slides.pages.map((page) => page.items.map((item) => item.type).includes("chart"))).toContain(true);
    expect(JSON.stringify(slides.pages.map((page) => pageOps(page, theme, "vi")))).not.toMatch(/NaN|Infinity/);
  });
});

it("writes a PDF whose table points at every part", async () => {
  const text = await pdfOf([{ jpeg: new Uint8Array([255, 216, 255]), wide: 10, tall: 10, w: 100, h: 50 }, { jpeg: new Uint8Array([255, 216]), wide: 1, tall: 1, w: 20000, h: 100 }]).arrayBuffer().then((raw) => new TextDecoder("latin1").decode(raw));
  const starts = [...text.matchAll(/^(\d{10}) 00000 n /gm)].map((row) => Number(row[1]));
  starts.forEach((at, n) => expect(text.slice(at, at + 7)).toBe(`${n + 1} 0 obj`));
  expect(text.slice(Number(/startxref\n(\d+)/.exec(text)![1])).startsWith("xref")).toBe(true);
});

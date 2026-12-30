import { useMemo, useRef, useState } from "react";
import { Canvas, type CanvasHandle, type Tool } from "./Canvas";
import { ChartEditor, TableEditor } from "./GridEditor";
import { Icon } from "./Icon";
import { Inspector } from "./Inspector";
import { Marks } from "./Marks";
import { addPicture, say } from "./boardsApi";
import { pageOps, paperOf } from "./draw";
import { copied, newId, SHAPES, WORDS, type CanvasDoc, type Item, type Page, type ShapeName, type Theme } from "./model";
import type { W } from "./text";

function Thumb({ page, doc, lang }: { page: Page; doc: CanvasDoc; lang: string }) {
  const ops = useMemo(() => pageOps(page, doc.theme, lang), [page, doc.theme, lang]);
  return <svg viewBox={`0 0 ${doc.w} ${doc.h}`} style={{ background: paperOf(page, doc.theme) }} aria-hidden="true"><Marks ops={ops} /></svg>;
}

/** Slides, designs and whiteboards: the tools, the pages, the board and the settings of what is selected. */
export function Editor({ doc, free, speaker, themes, lang, w, locked, pageId, setPageId, picked, setPicked, onDoc, onError }: {
  doc: CanvasDoc; free: boolean; speaker: boolean; themes: Record<string, Theme>; lang: string; w: W; locked: boolean; pageId: string; setPageId: (id: string) => void;
  picked: Set<string>; setPicked: (ids: Set<string>) => void; onDoc: (doc: CanvasDoc, key?: string) => void; onError: (text: string) => void;
}) {
  const board = useRef<CanvasHandle>(null);
  const file = useRef<HTMLInputElement>(null);
  const swap = useRef<string | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [shape, setShape] = useState<ShapeName>("round");
  const [shapes, setShapes] = useState(false);
  const [grid, setGrid] = useState<string | null>(null);
  const place = Math.max(0, doc.pages.findIndex((page) => page.id === pageId));
  const page = doc.pages[place];
  const latest = useRef(doc);
  latest.current = doc;
  const unit = free ? 1 : Math.min(doc.w, doc.h) / 720;

  const setPage = (change: Partial<Page>, key?: string) => {
    latest.current = { ...latest.current, pages: latest.current.pages.map((row) => (row.id === page.id ? { ...row, ...change } : row)) };
    onDoc(latest.current, key);
  };
  const onItems = (items: Item[], key?: string) => setPage({ items }, key);
  const add = (item: Item) => { onItems([...page.items, item]); setPicked(new Set([item.id])); setTool("select"); };
  const open = (id: string) => { setPageId(id); setPicked(new Set()); };
  const pages = (rows: Page[], show: string) => { latest.current = { ...doc, pages: rows }; onDoc(latest.current); open(show); };

  const picture = async (files: FileList | null) => {
    const given = files?.[0];
    if (!given) return;
    try {
      const made = await addPicture(given);
      const items = latest.current.pages.find((row) => row.id === page.id)?.items || [];
      if (swap.current) onItems(items.map((item) => (item.id === swap.current && item.type === "image" ? { ...item, image: made.id } : item)));
      else {
        const by = Math.min(1, (420 * unit) / made.w, (420 * unit) / made.h);
        const [wide, tall] = [Math.round(made.w * by), Math.round(made.h * by)];
        const item: Item = { id: newId(), type: "image", ...board.current!.place(wide, tall), w: wide, h: tall, image: made.id, fit: "cover", alt: "", radius: 0 };
        onItems([...items, item]);
        setPicked(new Set([item.id]));
      }
    } catch (problem) { onError(say(problem, lang)); }
    swap.current = null;
  };

  const button = (name: Tool, label: string, hint: string) => <button key={name} type="button" className={`bd-icon${tool === name ? " is-on" : ""}`} aria-label={label} title={`${label} (${hint})`} aria-pressed={tool === name} onClick={() => { setTool(name); setShapes(false); }}><Icon name={name} /></button>;
  const edited = grid ? page.items.find((item) => item.id === grid) : undefined;

  return (
    <div className={`bd-editor${free ? " is-free" : ""}`}>
      {!free && (
        <nav className="bd-pages" aria-label={w.pages}>
          <ol>
            {doc.pages.map((row, n) => (
              <li key={row.id} draggable={!locked} onDragStart={(event) => event.dataTransfer.setData("text/x-page", row.id)} onDragOver={(event) => event.dataTransfer.types.includes("text/x-page") && event.preventDefault()}
                onDrop={(event) => { const id = event.dataTransfer.getData("text/x-page"); const moving = doc.pages.find((other) => other.id === id); if (!moving || id === row.id) return; event.preventDefault(); const rest = doc.pages.filter((other) => other.id !== id); const down = doc.pages.indexOf(moving) < n; rest.splice(rest.indexOf(row) + (down ? 1 : 0), 0, moving); pages(rest, id); }}>
                <button type="button" className={row.id === page.id ? "is-on" : ""} aria-current={row.id === page.id} aria-label={`${w.pages} ${n + 1}`} onClick={() => open(row.id)}><span>{n + 1}</span><Thumb page={row} doc={doc} lang={lang} /></button>
              </li>
            ))}
          </ol>
          <div className="bd-tools">
            <button type="button" className="bd-icon" disabled={locked || doc.pages.length >= 100} aria-label={w.addPage} title={w.addPage} onClick={() => { const fresh: Page = { id: newId("p"), bg: "$bg", notes: "", items: free ? [] : [{ id: newId(), type: "text", ...WORDS, x: 72 * unit, y: 56 * unit, w: doc.w - 144 * unit, h: 54 * unit, text: w.heading, size: 40 * unit, bold: true }] }; pages([...doc.pages.slice(0, place + 1), fresh, ...doc.pages.slice(place + 1)], fresh.id); }}><Icon name="plus" /></button>
            <button type="button" className="bd-icon" disabled={locked || doc.pages.length >= 100} aria-label={w.copyPage} title={w.copyPage} onClick={() => { const twin = { ...page, id: newId("p"), items: copied(page.items, 0, 0) }; pages([...doc.pages.slice(0, place + 1), twin, ...doc.pages.slice(place + 1)], twin.id); }}><Icon name="copy" /></button>
            <button type="button" className="bd-icon" disabled={locked || place === 0} aria-label={w.up} title={w.up} onClick={() => { const rows = [...doc.pages]; [rows[place - 1], rows[place]] = [rows[place], rows[place - 1]]; pages(rows, page.id); }}><Icon name="up" /></button>
            <button type="button" className="bd-icon" disabled={locked || place === doc.pages.length - 1} aria-label={w.down} title={w.down} onClick={() => { const rows = [...doc.pages]; [rows[place + 1], rows[place]] = [rows[place], rows[place + 1]]; pages(rows, page.id); }}><Icon name="low" /></button>
            <button type="button" className="bd-icon" disabled={locked || doc.pages.length === 1} aria-label={w.removePage} title={w.removePage} onClick={() => pages(doc.pages.filter((row) => row !== page), doc.pages[place ? place - 1 : 1].id)}><Icon name="bin" /></button>
          </div>
        </nav>
      )}
      <div className="bd-middle">
        <Canvas ref={board} page={page} doc={doc} free={free} lang={lang} w={w} tool={tool} setTool={setTool} shape={shape} locked={locked} picked={picked} setPicked={setPicked} onItems={onItems} onGrid={setGrid} onError={onError} />
        {!locked && (
          <div className="bd-dock" role="toolbar" aria-label={w.more}>
            {button("select", w.select, "V")}{button("hand", w.hand, "H")}{button("text", w.text, "T")}{free && button("note", w.note, "N")}
            <button type="button" className={`bd-icon${tool === "shape" ? " is-on" : ""}`} aria-label={w.shape} title={`${w.shape} (R)`} aria-expanded={shapes} onClick={() => { setTool("shape"); setShapes(!shapes); }}><Icon name="shape" /></button>
            {button("line", w.line, "L")}{button("pen", w.pen, "P")}{button("mark", w.mark, "M")}{button("erase", w.erase, "E")}{free && button("frame", w.frame, "F")}
            <button type="button" className="bd-icon" aria-label={w.image} title={w.image} onClick={() => { swap.current = null; file.current?.click(); }}><Icon name="image" /></button>
            <button type="button" className="bd-icon" aria-label={w.table} title={w.table} onClick={() => { const item: Item = { id: newId(), type: "table", ...board.current!.place(560 * unit, 160 * unit), w: 560 * unit, h: 160 * unit, size: 17 * unit, color: "$ink", rows: [["", "", ""], ["", "", ""], ["", "", ""], ["", "", ""]] }; add(item); setGrid(item.id); }}><Icon name="table" /></button>
            <button type="button" className="bd-icon" aria-label={w.chart} title={w.chart} onClick={() => { const item: Item = { id: newId(), type: "chart", ...board.current!.place(600 * unit, 340 * unit), w: 600 * unit, h: 340 * unit, size: 15 * unit, chart: { type: "bar", labels: ["A", "B", "C"], series: [{ name: w.value, values: [1, 2, 3] }], unit: "" } }; add(item); setGrid(item.id); }}><Icon name="chart" /></button>
            {shapes && <div className="bd-pop">{SHAPES.map((name) => <button key={name} type="button" className={shape === name ? "is-on" : ""} onClick={() => { setShape(name); setTool("shape"); setShapes(false); }}>{w[name]}</button>)}</div>}
          </div>
        )}
        <div className="bd-zoom">
          <button type="button" className="bd-icon" aria-label={w.zoomOut} title={w.zoomOut} onClick={() => board.current?.zoom(1 / 1.25)}><Icon name="minus" /></button>
          <button type="button" className="bd-icon" aria-label={w.fit} title={w.fit} onClick={() => board.current?.fit()}><Icon name="fit" /></button>
          <button type="button" className="bd-icon" aria-label={w.zoomIn} title={w.zoomIn} onClick={() => board.current?.zoom(1.25)}><Icon name="plus" /></button>
        </div>
      </div>
      {!locked && <Inspector page={page} doc={doc} themes={themes} free={free} speaker={speaker} picked={picked} setPicked={setPicked} w={w} onItems={onItems} onPage={setPage} onTheme={(theme) => onDoc({ ...doc, theme })} onGrid={setGrid} onPicture={(id) => { swap.current = id; file.current?.click(); }} />}
      <input ref={file} type="file" accept="image/*" hidden onChange={(event) => { void picture(event.target.files); event.target.value = ""; }} />
      {edited?.type === "chart" && <ChartEditor chart={edited.chart} w={w} onClose={() => setGrid(null)} onDone={(chart) => { setGrid(null); onItems(page.items.map((item) => (item.id === edited.id ? ({ ...item, chart } as Item) : item))); }} />}
      {edited?.type === "table" && <TableEditor title={w.editTable} rows={edited.rows} w={w} onClose={() => setGrid(null)} onDone={(rows) => { setGrid(null); const tall = edited.h / edited.rows.length; onItems(page.items.map((item) => (item.id === edited.id ? ({ ...item, rows, h: tall * rows.length } as Item) : item))); }} />}
    </div>
  );
}

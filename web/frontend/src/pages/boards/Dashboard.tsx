import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChartView } from "./ChartView";
import { Dialog } from "./Dialog";
import { chartName, TableEditor } from "./GridEditor";
import { Icon } from "./Icon";
import { liveRows, readWorkbook, say } from "./boardsApi";
import { bigNumber, cellText, change, figureOf, numericColumns, parseTable, readCell, sourceFrom } from "./data";
import { full } from "./draw";
import { CHARTS, newId, type Cell, type DashDoc, type ShopRow, type Source, type Theme, type Widget } from "./model";
import type { W } from "./text";

const SortableList = lazy(() => import("../../components/dnd/SortableList")) as typeof import("../../components/dnd/SortableList").default;

/** The sources with the shop's rows of this moment. */
export function useSources(doc: DashDoc | null, board: string): { sources: Source[]; loading: boolean; failed: boolean; refresh: () => void } {
  const [rows, setRows] = useState<Record<string, Source>>({});
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const wanted = useMemo(() => (doc?.sources || []).filter((source) => source.kind === "shop"), [doc?.sources]);
  const key = JSON.stringify(wanted);
  const turn = useRef(0);
  const refresh = useCallback(() => {
    const asked = JSON.parse(key) as Source[];
    if (!asked.length) return;
    const mine = ++turn.current;
    setLoading(true);
    liveRows(asked, board).then((found) => { if (mine === turn.current) { setRows(Object.fromEntries(found.map((source) => [source.id, source]))); setFailed(false); } }, () => mine === turn.current && setFailed(true)).finally(() => mine === turn.current && setLoading(false));
  }, [key, board]);
  useEffect(() => {
    refresh();
    const timer = window.setInterval(() => { if (document.visibilityState === "visible") refresh(); }, 300_000);
    return () => window.clearInterval(timer);
  }, [refresh]);
  const sources = useMemo(() => (doc?.sources || []).map((source) => (source.kind === "shop" && rows[source.id] ? { ...rows[source.id], title: source.title } : source)), [doc?.sources, rows]);
  return { sources, loading, failed, refresh };
}

export function when(at: string | undefined): string {
  const date = at ? new Date(at) : null;
  return date && !Number.isNaN(date.getTime()) ? `${date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })} ${String(date.getDate()).padStart(2, "0")}/${String(date.getMonth() + 1).padStart(2, "0")}` : "";
}

function Table({ columns, rows, numeric, hidden, lang, w }: { columns: string[]; rows: Cell[][]; numeric: boolean[]; hidden: number; lang: string; w: W }) {
  return (
    <div className="bd-table"><table>
      <thead><tr>{columns.map((name, n) => <th key={n} scope="col" className={numeric[n] ? "is-number" : ""}>{name}</th>)}</tr></thead>
      <tbody>{rows.map((row, r) => <tr key={r}>{row.map((cell, n) => <td key={n} className={numeric[n] ? "is-number" : ""}>{cellText(cell, lang)}</td>)}</tr>)}</tbody>
    </table>{hidden > 0 && <p className="bd-quiet">{w.showing.replace("{n}", String(hidden))}</p>}</div>
  );
}

function Card({ widget, sources, theme, lang, w, loading, picked, onPick, onEdit, onRemove }: { widget: Widget; sources: Source[]; theme: Theme; lang: string; w: W; loading: boolean; picked: boolean; onPick?: () => void; onEdit?: () => void; onRemove?: () => void }) {
  const [table, setTable] = useState(false);
  const figure = useMemo(() => figureOf(widget, sources), [widget, sources]);
  const source = sources.find((row) => row.id === widget.source);
  const waiting = loading && source?.kind === "shop" && !source.rows;
  return (
    <section className={`bd-card is-${widget.type}${picked ? " is-picked" : ""}`} data-span={widget.span} aria-label={widget.title || widget.text?.slice(0, 40)} onClick={onPick && ((event) => { if (!(event.target as Element).closest("button, a, select")) onPick(); })}>
      <header>
        <h3>{widget.title}</h3>
        <div className="bd-card-tools">
          {figure.state === "chart" && <button type="button" className="bd-icon" onClick={() => setTable(!table)} aria-pressed={table} aria-label={`${table ? w.asChart : w.asTable}: ${widget.title}`} title={table ? w.asChart : w.asTable}><Icon name={table ? "chart" : "table"} size={16} /></button>}
          {onEdit && <button type="button" className="bd-icon" onClick={onEdit} aria-label={`${w.editPart}: ${widget.title}`} title={w.editPart}><Icon name="edit" size={16} /></button>}
          {onRemove && <button type="button" className="bd-icon" onClick={onRemove} aria-label={`${w.remove}: ${widget.title}`} title={w.remove}><Icon name="bin" size={16} /></button>}
        </div>
      </header>
      {waiting ? <div className="bd-wait" role="status">{w.loading}</div>
        : figure.state === "text" ? <div className="bd-text">{(widget.text || "").split("\n").map((line, n) => (/^\s*[-•]\s+/.test(line) ? <p key={n} className="is-point">{line.replace(/^\s*[-•]\s+/, "")}</p> : <p key={n}>{line}</p>))}</div>
        : figure.state === "missing" ? <p className="bd-quiet">{source?.problem ? w.noShop : w.missing}</p>
        : figure.state === "empty" ? <p className="bd-quiet">{w.noRows}</p>
        : figure.state === "kpi" ? <Kpi widget={widget} value={figure.value} before={figure.before} lang={lang} w={w} />
        : figure.state === "table" ? <Table {...figure} lang={lang} w={w} />
        : table ? <Table columns={[widget.label || w.labels, ...figure.chart.series.map((row) => row.name || w.count)]} rows={figure.chart.labels.map((label, n) => [label, ...figure.chart.series.map((row) => row.values[n] ?? "")])} numeric={[false, ...figure.chart.series.map(() => true)]} hidden={0} lang={lang} w={w} />
        : <ChartView chart={figure.chart} theme={theme} lang={lang} label={widget.title} />}
      {source && widget.type !== "text" && <p className="bd-source">{source.kind === "shop" ? w.live : source.title}{source.at ? ` · ${w.updated} ${when(source.at)}` : ""}</p>}
    </section>
  );
}

function Kpi({ widget, value, before, lang, w }: { widget: Widget; value: number; before: number | null; lang: string; w: W }) {
  const step = change(value, before);
  const share = widget.goal ? Math.round((value / widget.goal) * 100) : null;
  return (
    <div className="bd-kpi">
      <strong title={full(value, lang, widget.unit)}>{bigNumber(value, widget.unit, lang)}</strong>
      {step !== null && <span className={step > 0 ? "is-up" : step < 0 ? "is-down" : ""}>{step > 0 ? "▲" : step < 0 ? "▼" : "="} {full(Math.abs(step), lang, "%")} <em>{w.before}</em></span>}
      {share !== null && <><div className="bd-goal" role="meter" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.max(0, Math.min(100, share))} aria-label={w.goal}><i style={{ width: `${Math.max(0, Math.min(100, share))}%` }} /></div><span>{share}% <em>{w.ofGoal} {bigNumber(widget.goal!, widget.unit, lang)}</em></span></>}
    </div>
  );
}

export function Dashboard({ doc, shops, live, lang, w, still, fixed, own, picked, setPicked, onDoc, onError }: {
  doc: DashDoc; shops: ShopRow[]; live: ReturnType<typeof useSources>; lang: "vi" | "en"; w: W; still: boolean; fixed: boolean; own: boolean; picked: Set<string>; setPicked: (ids: Set<string>) => void; onDoc: (doc: DashDoc, key?: string) => void; onError: (text: string) => void;
}) {
  const [editing, setEditing] = useState<Widget | null>(null);
  const [dataOpen, setDataOpen] = useState(false);
  const { sources } = live;
  const theme = doc.theme;
  const shopSources = doc.sources.filter((source) => source.kind === "shop");
  const setShop = (part: Partial<Source>) => onDoc({ ...doc, sources: doc.sources.map((source) => (source.kind === "shop" ? { ...source, ...part } : source)) });
  const card = (widget: Widget) => (
    <Card widget={widget} sources={sources} theme={theme} lang={lang} w={w} loading={live.loading} picked={!still && picked.has(widget.id)} onPick={still ? undefined : () => setPicked(picked.has(widget.id) ? new Set() : new Set([widget.id]))}
      onEdit={still ? undefined : () => setEditing(widget)} onRemove={still ? undefined : () => { onDoc({ ...doc, widgets: doc.widgets.filter((row) => row.id !== widget.id) }); setPicked(new Set()); }} />
  );
  const add = () => {
    const source = sources.find((row) => row.rows?.length);
    const values = source ? numericColumns(source) : [];
    setEditing(source ? { id: newId("w"), type: "bar", title: "", span: 6, source: source.id, label: source.columns?.find((name) => !values.includes(name)) || source.columns?.[0], values: values.slice(0, 1), math: "sum", unit: "", top: 0, order: "given" } : { id: newId("w"), type: "text", title: "", span: 12, text: "" });
  };
  return (
    <div className="bd-dash" style={{ "--d-bg": theme.bg, "--d-ink": theme.ink, "--d-muted": theme.muted, "--d-accent": theme.accent, "--d-soft": theme.soft, "--d-line": theme.line, "--d-on": theme.on } as React.CSSProperties}>
      <div className="bd-dash-in">
        <div className="bd-filters">
          {shopSources.length > 0 && <>
            {!fixed && <label>{w.period}<select value={shopSources[0].days} onChange={(event) => setShop({ days: Number(event.target.value) })}>{[...new Set([7, 14, 30, 90, 180, 365, shopSources[0].days || 30])].sort((a, b) => a - b).map((days) => <option key={days} value={days}>{days} {w.days}</option>)}</select></label>}
            {own && shops.length > 1 && <label>Shop<select value={shopSources[0].shop || 0} onChange={(event) => setShop({ shop: Number(event.target.value) })}><option value={0}>{w.allShops}</option>{shops.map((shop) => <option key={shop.id} value={shop.id}>{shop.name}</option>)}</select></label>}
            <button type="button" className="bd-button" onClick={live.refresh} disabled={live.loading}><Icon name="refresh" size={16} />{live.loading ? w.loading : w.refresh}</button>
          </>}
          {!still && <><button type="button" className="bd-button" onClick={() => setDataOpen(true)}><Icon name="data" size={16} />{w.dataTitle} ({doc.sources.length})</button><button type="button" className="bd-button is-main" onClick={add}><Icon name="plus" size={16} />{w.addPart}</button></>}
        </div>
        {live.failed && <p className="bd-warn" role="alert">{w.noShop}</p>}
        {!doc.widgets.length && <p className="bd-quiet">{w.emptyDash}</p>}
        {still ? <div className="bd-cards">{doc.widgets.map((widget) => <div key={widget.id} className="dnd-row">{card(widget)}</div>)}</div>
          : <Suspense fallback={<p className="bd-quiet">{w.loading}</p>}><SortableList items={doc.widgets} idOf={(widget) => widget.id} render={card} onReorder={(widgets) => onDoc({ ...doc, widgets })} handleLabel={w.moveHandle} className="bd-cards" as="div" rowAs="div" /></Suspense>}
      </div>
      {editing && <WidgetEditor given={editing} sources={sources} w={w} onClose={() => setEditing(null)} onDone={(widget) => { setEditing(null); onDoc({ ...doc, widgets: doc.widgets.some((row) => row.id === widget.id) ? doc.widgets.map((row) => (row.id === widget.id ? widget : row)) : [...doc.widgets, widget] }); }} />}
      {dataOpen && <DataWindow doc={doc} sources={sources} shops={shops} lang={lang} w={w} onDoc={onDoc} onClose={() => setDataOpen(false)} onError={onError} />}
    </div>
  );
}

function WidgetEditor({ given, sources, w, onDone, onClose }: { given: Widget; sources: Source[]; w: W; onDone: (widget: Widget) => void; onClose: () => void }) {
  const [widget, setWidget] = useState(given);
  const set = (part: Partial<Widget>) => setWidget((old) => ({ ...old, ...part }));
  const source = sources.find((row) => row.id === widget.source);
  const columns = source?.columns || [];
  const numbers = source ? numericColumns(source) : [];
  const chart = CHARTS.includes(widget.type as (typeof CHARTS)[number]);
  const many = chart && widget.type !== "donut" || widget.type === "table";
  const pickSource = (id: string) => {
    const next = sources.find((row) => row.id === id);
    const figures = next ? numericColumns(next) : [];
    set({ source: id, label: next?.columns?.find((name) => !figures.includes(name)) || next?.columns?.[0], values: figures.slice(0, 1) });
  };
  const kinds = [...(sources.length ? ["kpi", ...CHARTS, "table"] : []), "text"] as Widget["type"][];
  const names: Record<string, string> = { kpi: w.kpi, table: w.table, text: w.text };
  const ready = widget.type === "text" ? Boolean(widget.text?.trim() || widget.title.trim()) : Boolean(source && (widget.type === "table" || widget.math === "count" || widget.values?.length));
  return (
    <Dialog title={given.title || w.addPart} closeLabel={w.close} onClose={onClose} foot={<><button type="button" className="bd-button" onClick={onClose}>{w.cancel}</button><button type="button" className="bd-button is-main" disabled={!ready} onClick={() => onDone({ ...widget, title: widget.title.trim() || (widget.type === "text" ? "" : widget.values?.[0] || source?.title || "") })}>{w.done}</button></>}>
      <div className="bd-form">
        <label className="bd-field">{w.kind}<select value={widget.type} onChange={(event) => { const type = event.target.value as Widget["type"]; set({ type, ...(type !== "text" && !widget.source ? { source: sources[0]?.id, values: [], math: "sum", order: "given", top: 0, unit: "" } : {}), ...((type === "kpi" || type === "donut") && widget.values && widget.values.length > 1 ? { values: widget.values.slice(0, 1) } : {}) }); }}>{kinds.map((kind) => <option key={kind} value={kind}>{names[kind] || chartName(kind as (typeof CHARTS)[number], w)}</option>)}</select></label>
        <label className="bd-field">{w.heading}<input value={widget.title} maxLength={120} onChange={(event) => set({ title: event.target.value })} /></label>
        {widget.type === "text" && <label className="bd-field is-wide">{w.content}<textarea rows={6} value={widget.text || ""} onChange={(event) => set({ text: event.target.value })} /></label>}
        {widget.type !== "text" && <>
          <label className="bd-field">{w.source}<select value={widget.source} onChange={(event) => pickSource(event.target.value)}>{sources.map((row) => <option key={row.id} value={row.id}>{row.title}</option>)}</select></label>
          {widget.type !== "table" && <label className="bd-field">{w.math}<select value={widget.math} onChange={(event) => set({ math: event.target.value as Widget["math"] })}>{(["sum", "avg", "count", "max", "min", "last"] as const).map((math) => <option key={math} value={math}>{w[math]}</option>)}</select></label>}
          {(chart || widget.type === "table") && <label className="bd-field">{w.label}<select value={widget.label} onChange={(event) => set({ label: event.target.value })}>{columns.map((name) => <option key={name}>{name}</option>)}</select></label>}
          <fieldset className="bd-field is-wide"><legend>{w.values}</legend>
            {(widget.type === "table" ? columns : numbers).map((name) => <label key={name} className="bd-check"><input type={many ? "checkbox" : "radio"} name="value" checked={widget.values?.includes(name) || false} onChange={() => set({ values: many ? (widget.values?.includes(name) ? widget.values.filter((row) => row !== name) : [...(widget.values || []), name].slice(0, 8)) : [name] })} />{name}</label>)}
          </fieldset>
          {(chart || widget.type === "table") && <><label className="bd-field">{w.order}<select value={widget.order} onChange={(event) => set({ order: event.target.value as Widget["order"] })}>{(["given", "high", "low"] as const).map((order) => <option key={order} value={order}>{w[order]}</option>)}</select></label>
            <label className="bd-field">{w.limit}<input type="number" min={0} max={60} value={widget.top || 0} onChange={(event) => set({ top: Math.max(0, Math.min(60, Number(event.target.value) || 0)) })} /></label></>}
          {widget.type !== "table" && <label className="bd-field">{w.unit}<input value={widget.unit || ""} maxLength={12} placeholder="đ, %, kg" onChange={(event) => set({ unit: event.target.value })} /></label>}
          {widget.type === "kpi" && <label className="bd-field">{w.goal}<input inputMode="decimal" defaultValue={widget.goal ?? ""} onChange={(event) => { const value = readCell(event.target.value); set({ goal: typeof value === "number" && value > 0 ? value : undefined }); }} /></label>}
        </>}
        <label className="bd-field">{w.span}<select value={widget.span} onChange={(event) => set({ span: Number(event.target.value) })}>{[...new Set([3, 4, 6, 8, 12, widget.span])].sort((a, b) => a - b).map((span) => <option key={span} value={span}>{({ 3: w.quarter, 4: w.third, 6: w.half, 8: w.twoThirds, 12: w.fullWidth } as Record<number, string>)[span] || `${span}/12`}</option>)}</select></label>
      </div>
    </Dialog>
  );
}

const day = (cell: Cell) => String(cell ?? "");

/** Adds tables from a paste, a file or the shop. Also used to begin a dashboard. */
export function DataSourcePicker({ w, lang, shops, onAdd, onError }: { w: W; lang: "vi" | "en"; shops: ShopRow[]; onAdd: (sources: Source[]) => void; onError: (text: string) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const read = async (file: File) => {
    setBusy(true);
    try {
      if (/\.xlsx$/i.test(file.name)) onAdd((await readWorkbook(file)).map((source) => ({ ...source, id: newId("s") })));
      else {
        const source = sourceFrom(file.name.replace(/\.\w+$/, "").slice(0, 80), parseTable(await file.text()));
        if (source) onAdd([source]); else onError(w.notReadable);
      }
    } catch (problem) { onError(say(problem, lang)); } finally { setBusy(false); }
  };
  return (
    <div className="bd-add-data">
      <label className="bd-button">{busy ? w.loading : <><Icon name="up" size={16} />{w.upload}</>}<input type="file" hidden disabled={busy} accept=".xlsx,.csv,.tsv,.txt" onChange={(event) => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void read(file); }} /></label>
      {shops.length > 0 && <div className="bd-row">{(["totals", "days", "channels", "products"] as const).map((figure) => <button key={figure} type="button" className="bd-button" onClick={() => onAdd([{ id: newId("s"), title: w[`figure_${figure}`], kind: "shop", figure, days: 30, shop: 0, lang }])}><Icon name="plus" size={16} />{w[`figure_${figure}`]}</button>)}</div>}
      <label className="bd-field">{w.pasteData}<textarea rows={5} value={text} placeholder={w.pasteDataHint} onChange={(event) => setText(event.target.value)} /></label>
      <button type="button" className="bd-button is-main" disabled={!text.trim()} onClick={() => { const source = sourceFrom(w.dataTitle, parseTable(text)); if (source) { onAdd([source]); setText(""); } else onError(w.notReadable); }}>{w.useTable}</button>
    </div>
  );
}

function DataWindow({ doc, sources, shops, lang, w, onDoc, onClose, onError }: { doc: DashDoc; sources: Source[]; shops: ShopRow[]; lang: "vi" | "en"; w: W; onDoc: (doc: DashDoc, key?: string) => void; onClose: () => void; onError: (text: string) => void }) {
  const [open, setOpen] = useState<Source | null>(null);
  const [sure, setSure] = useState<string | null>(null);
  if (open) {
    const rows = [open.columns || [], ...(open.rows || []).map((row) => row.map(day))];
    return <TableEditor title={open.title} rows={rows} w={w} most={3001} wide={30} onClose={() => setOpen(null)} onDone={(next) => {
      const made = sourceFrom(open.title, next.filter((row, n) => n === 0 || row.some((cell) => cell.trim())));
      setOpen(null);
      if (!made) { onError(w.notReadable); return; }
      // A renamed column keeps its place in the parts that show it.
      const names = new Map((open.columns || []).map((name, n) => [name, made.columns!.length === open.columns!.length ? made.columns![n] : name]));
      onDoc({ ...doc, sources: doc.sources.map((source) => (source.id === open.id ? { ...made, id: open.id } : source)), widgets: doc.widgets.map((widget) => (widget.source === open.id ? { ...widget, label: names.get(widget.label || "") || widget.label, values: widget.values?.map((name) => names.get(name) || name) } : widget)) });
    }} />;
  }
  return (
    <Dialog title={w.dataTitle} closeLabel={w.close} onClose={onClose}>
      <ul className="bd-sources">
        {doc.sources.map((source) => {
          const used = doc.widgets.filter((widget) => widget.source === source.id).length;
          const filled = sources.find((row) => row.id === source.id);
          return (
            <li key={source.id}>
              <input aria-label={w.name} value={source.title} maxLength={80} onChange={(event) => onDoc({ ...doc, sources: doc.sources.map((row) => (row.id === source.id ? { ...row, title: event.target.value } : row)) }, `source${source.id}`)} />
              <span className="bd-quiet">{source.kind === "shop" ? w.live : `${source.rows?.length || 0} ${w.rowsOf}`}{filled?.at ? ` · ${w.updated} ${when(filled.at)}` : ""}</span>
              {sure === source.id ? <span className="bd-row"><span>{w.usedBy.replace("{n}", String(used))}</span><button type="button" className="bd-button is-danger" onClick={() => { setSure(null); onDoc({ ...doc, sources: doc.sources.filter((row) => row.id !== source.id), widgets: doc.widgets.filter((widget) => widget.source !== source.id) }); }}>{w.remove}</button><button type="button" className="bd-button" onClick={() => setSure(null)}>{w.keep}</button></span>
                : <span className="bd-row">{source.kind === "table" && <button type="button" className="bd-button" onClick={() => setOpen(source)}><Icon name="edit" size={16} />{w.editData}</button>}<button type="button" className="bd-icon" aria-label={`${w.remove}: ${source.title}`} title={w.remove} onClick={() => setSure(source.id)}><Icon name="bin" size={16} /></button></span>}
            </li>
          );
        })}
      </ul>
      {doc.sources.length < 12 && <><h3>{w.addData}</h3><DataSourcePicker w={w} lang={lang} shops={shops} onError={onError} onAdd={(more) => onDoc({ ...doc, sources: [...doc.sources, ...more].slice(0, 12) })} /></>}
    </Dialog>
  );
}

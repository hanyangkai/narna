import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DataSourcePicker, when } from "./Dashboard";
import { Dialog } from "./Dialog";
import { Icon } from "./Icon";
import { askBoard, copyBoard, listBoards, makeBoard, removeBoard, say } from "./boardsApi";
import { numericColumns } from "./data";
import { DESIGN_SIZES, newId, type BoardRow, type Kind, type SharedRow, type ShopRow, type Source, type Widget } from "./model";
import { useWords } from "./text";
import "./boards.css";

const KINDS: Kind[] = ["slides", "dashboard", "whiteboard", "design"];
const ICONS: Record<Kind, string> = { slides: "play", dashboard: "chart", whiteboard: "note", design: "image" };

/** A first view of a table: totals, one chart, then the rows. */
export function firstWidgets(source: Source): Widget[] {
  const numbers = numericColumns(source);
  const label = source.columns?.find((name) => !numbers.includes(name)) || source.columns?.[0] || "";
  const figures = numbers.filter((name) => name !== label);
  const base = { source: source.id, label, math: "sum" as const, unit: "", top: 0, order: "given" as const };
  return [
    ...figures.slice(0, 4).map((name): Widget => ({ ...base, id: newId("w"), type: "kpi", title: name, values: [name], span: 3 })),
    ...(figures.length ? [{ ...base, id: newId("w"), type: "bar", title: figures[0], values: figures.slice(0, 1), top: 12, span: 12 } as Widget] : []),
    { ...base, id: newId("w"), type: "table", title: source.title, values: [], span: 12 },
  ];
}

export function BoardsHome() {
  const { w, lang } = useWords();
  const go = useNavigate();
  const [kind, setKind] = useState<Kind>("slides");
  const [size, setSize] = useState<(typeof DESIGN_SIZES)[number]>("post");
  const [ask, setAsk] = useState("");
  const [material, setMaterial] = useState("");
  const [more, setMore] = useState(false);
  const [rows, setRows] = useState<BoardRow[] | null>(null);
  const [shared, setShared] = useState<SharedRow[]>([]);
  const [shops, setShops] = useState<ShopRow[]>([]);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [sure, setSure] = useState<string | null>(null);
  const [data, setData] = useState(false);

  const load = useCallback(() => { setFailed(false); listBoards().then((found) => { setRows(found.boards); setShared(found.shared); setShops(found.shops); }, () => setFailed(true)); }, []);
  useEffect(load, [load]);
  const run = async (name: string, work: () => Promise<{ id: string } | void>) => {
    setBusy(name);
    setError("");
    try { const made = await work(); if (made) go(`/boards/${made.id}`); else load(); } catch (problem) { setError(say(problem, lang)); } finally { setBusy(""); }
  };
  const hint = { slides: w.askSlides, dashboard: w.askDashboard, whiteboard: w.askWhiteboard, design: w.askDesign }[kind];

  return (
    <div className="app-panel bd-home">
      <div className="app-panel-inner app-panel-wide">
        <h1>{w.title}</h1>
        <p className="app-muted">{w.intro}</p>
        <form className="bd-make" onSubmit={(event) => { event.preventDefault(); void run("ask", () => askBoard({ kind, ask, material, size, lang })); }}>
          <div className="bd-kinds" role="group" aria-label={w.kind}>{KINDS.map((name) => <button key={name} type="button" className={kind === name ? "is-on" : ""} aria-pressed={kind === name} onClick={() => setKind(name)}><Icon name={ICONS[name]} size={18} />{w[name]}</button>)}</div>
          {kind === "design" && <div className="bd-row" role="group" aria-label={w.size}>{DESIGN_SIZES.map((name) => <button key={name} type="button" className={`bd-button${size === name ? " is-on" : ""}`} aria-pressed={size === name} onClick={() => setSize(name)}>{w[name]}</button>)}</div>}
          <textarea rows={3} value={ask} maxLength={4000} aria-label={w.make} placeholder={hint} onChange={(event) => setAsk(event.target.value)} />
          {more ? <textarea rows={6} value={material} maxLength={60000} aria-label={w.material} placeholder={w.material} onChange={(event) => setMaterial(event.target.value)} /> : <button type="button" className="bd-link" onClick={() => setMore(true)}><Icon name="plus" size={16} />{w.material}</button>}
          <div className="bd-row">
            <button type="submit" className="bd-button is-main" disabled={Boolean(busy) || !ask.trim()}><Icon name="star" size={18} />{busy === "ask" ? w.making : w.make}</button>
            {kind === "dashboard" ? <>
              <button type="button" className="bd-button" disabled={Boolean(busy)} onClick={() => setData(true)}><Icon name="table" size={18} />{w.fromData}</button>
              {shops.length > 0 && <button type="button" className="bd-button" disabled={Boolean(busy)} onClick={() => void run("new", () => makeBoard({ kind, lang, title: w.shopData }))}><Icon name="chart" size={18} />{w.fromShop}</button>}
            </> : <button type="button" className="bd-button" disabled={Boolean(busy)} onClick={() => void run("new", () => makeBoard({ kind, size, lang, title: w[kind] }))}>{w.blank}</button>}
          </div>
          {error && <p className="bd-warn" role="alert">{error}</p>}
        </form>
        <h2>{w.mine}</h2>
        {failed ? <p role="alert">{w.loadFailed} <button type="button" className="bd-button" onClick={load}>{w.retry}</button></p> : !rows ? <p className="app-muted">{w.loading}</p> : !rows.length ? <p className="app-muted">{w.none}</p> : (
          <ul className="bd-list">
            {rows.map((row) => (
              <li key={row.id}>
                <Link to={`/boards/${row.id}`}><i className={`is-${row.kind}`}><Icon name={ICONS[row.kind]} size={20} /></i><span><strong>{row.title || w[row.kind]}</strong><small>{w[row.kind]} · {when(row.updatedAt)}</small></span></Link>
                {sure === row.id ? <div className="bd-row"><button type="button" className="bd-button is-danger" disabled={Boolean(busy)} onClick={() => { setSure(null); void run("remove", async () => { await removeBoard(row.id); }); }}>{w.sureRemove}</button><button type="button" className="bd-button" onClick={() => setSure(null)}>{w.keep}</button></div>
                  : <div className="bd-row"><button type="button" className="bd-icon" aria-label={`${w.copy}: ${row.title}`} title={w.copy} disabled={Boolean(busy)} onClick={() => void run("copy", async () => { await copyBoard(row.id, lang); })}><Icon name="copy" size={18} /></button><button type="button" className="bd-icon" aria-label={`${w.remove}: ${row.title}`} title={w.remove} onClick={() => setSure(row.id)}><Icon name="bin" size={18} /></button></div>}
              </li>
            ))}
          </ul>
        )}
        {shared.length > 0 && <><h2>{w.sharedWithMe}</h2><ul className="bd-list">{shared.map((row) => <li key={row.id}><Link to={`/boards/${row.id}`}><i><Icon name={ICONS[row.kind]} size={20} /></i><span><strong>{row.title}</strong><small>{w[row.kind]} · {w.sharedBy} {row.from} · {w[`role_${row.role}`]}</small></span></Link></li>)}</ul></>}
      </div>
      {data && <Dialog title={w.fromData} closeLabel={w.close} onClose={() => setData(false)}>
        {error && <p className="bd-warn" role="alert">{error}</p>}
        <DataSourcePicker w={w} lang={lang} shops={[]} onError={setError} onAdd={(sources) => void run("new", () => makeBoard({ kind: "dashboard", title: sources[0].title, doc: { sources, widgets: sources.slice(0, 3).flatMap(firstWidgets) } }))} />
      </Dialog>}
    </div>
  );
}

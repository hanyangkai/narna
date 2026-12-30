import { useState } from "react";
import { Dialog } from "./Dialog";
import { Icon } from "./Icon";
import { parseTable, readCell } from "./data";
import { CHARTS, type Chart, type ChartType } from "./model";
import type { W } from "./text";

/** A small spreadsheet: type in it, or paste a range from Excel. The first row holds the names. */
export function Grid({ rows, setRows, w, most, wide, shown = 200 }: { rows: string[][]; setRows: (rows: string[][]) => void; w: W; most: number; wide: number; shown?: number }) {
  const width = rows[0]?.length || 1;
  const paste = (text: string, r: number, c: number) => {
    const given = parseTable(text);
    const next = rows.map((row) => [...row]);
    const across = Math.min(wide, Math.max(width, c + Math.max(...given.map((row) => row.length))));
    given.forEach((row, n) => {
      if (r + n >= most) return;
      while (next.length <= r + n) next.push([]);
      row.forEach((cell, k) => { if (c + k < across) next[r + n][c + k] = cell; });
    });
    setRows(next.map((row) => Array.from({ length: across }, (_, n) => row[n] ?? "")));
  };
  return (
    <>
      <p className="bd-quiet">{w.pasteHint}{rows.length > shown + 1 ? ` ${w.firstRows}` : ""}</p>
      <div className="bd-grid">
        <table>
          <tbody>
            {rows.slice(0, shown + 1).map((row, r) => (
              <tr key={r}>
                {row.map((cell, c) => (
                  <td key={c}><input aria-label={`${r + 1}, ${c + 1}`} value={cell} onChange={(event) => setRows(rows.map((line, n) => (n === r ? line.map((old, k) => (k === c ? event.target.value : old)) : line)))}
                    onPaste={(event) => { const text = event.clipboardData.getData("text/plain"); if (/[\t\n]/.test(text.trim())) { event.preventDefault(); paste(text, r, c); } }} /></td>
                ))}
                <td className="bd-grid-tool">{r > 0 && rows.length > 2 && <button type="button" className="bd-icon" aria-label={`${w.removeRow} ${r + 1}`} title={w.removeRow} onClick={() => setRows(rows.filter((_, n) => n !== r))}><Icon name="close" size={14} /></button>}</td>
              </tr>
            ))}
            {width > 2 && <tr>{rows[0].map((_, c) => <td key={c} className="bd-grid-tool">{c > 0 && <button type="button" className="bd-icon" aria-label={`${w.removeColumn} ${c + 1}`} title={w.removeColumn} onClick={() => setRows(rows.map((row) => row.filter((__, n) => n !== c)))}><Icon name="close" size={14} /></button>}</td>)}<td /></tr>}
          </tbody>
        </table>
      </div>
      <div className="bd-row">
        <button type="button" className="bd-button" disabled={rows.length >= most} onClick={() => setRows([...rows, Array(width).fill("")])}><Icon name="plus" size={16} />{w.addRow}</button>
        <button type="button" className="bd-button" disabled={width >= wide} onClick={() => setRows(rows.map((row) => [...row, ""]))}><Icon name="plus" size={16} />{w.addColumn}</button>
      </div>
    </>
  );
}

export const chartName = (type: ChartType, w: W) => (type === "line" ? w.chartLine : w[type]);

export function ChartEditor({ chart, w, onDone, onClose }: { chart: Chart; w: W; onDone: (chart: Chart) => void; onClose: () => void }) {
  const [type, setType] = useState(chart.type);
  const [unit, setUnit] = useState(chart.unit);
  const [rows, setRows] = useState(() => [["", ...chart.series.map((row) => row.name)], ...chart.labels.map((label, n) => [label, ...chart.series.map((row) => (row.values[n] === null ? "" : String(row.values[n])))])]);
  const done = () => {
    const body = rows.slice(1).filter((row) => row.some((cell) => cell.trim()));
    if (!body.length) { onClose(); return; }
    onDone({ type, unit, labels: body.map((row) => row[0].slice(0, 60)), series: rows[0].slice(1).map((name, c) => ({ name: name.slice(0, 60) || `${w.series} ${c + 1}`, values: body.map((row) => { const value = readCell(row[c + 1] || ""); return typeof value === "number" ? value : null; }) })) });
  };
  return (
    <Dialog title={w.editData} closeLabel={w.close} onClose={onClose} wide foot={<><button type="button" className="bd-button" onClick={onClose}>{w.cancel}</button><button type="button" className="bd-button is-main" onClick={done}>{w.done}</button></>}>
      <div className="bd-row">
        <label className="bd-field">{w.chartKind}<select value={type} onChange={(event) => setType(event.target.value as ChartType)}>{CHARTS.map((name) => <option key={name} value={name}>{chartName(name, w)}</option>)}</select></label>
        <label className="bd-field">{w.unit}<input value={unit} maxLength={12} onChange={(event) => setUnit(event.target.value)} placeholder="đ, %, kg" /></label>
      </div>
      <Grid rows={rows} setRows={setRows} w={w} most={61} wide={9} />
    </Dialog>
  );
}

export function TableEditor({ title, rows: given, w, most = 40, wide = 12, onDone, onClose }: { title: string; rows: string[][]; w: W; most?: number; wide?: number; onDone: (rows: string[][]) => void; onClose: () => void }) {
  const [rows, setRows] = useState(given);
  return (
    <Dialog title={title} closeLabel={w.close} onClose={onClose} wide foot={<><button type="button" className="bd-button" onClick={onClose}>{w.cancel}</button><button type="button" className="bd-button is-main" onClick={() => onDone(rows)}>{w.done}</button></>}>
      <Grid rows={rows} setRows={setRows} w={w} most={most} wide={wide} />
    </Dialog>
  );
}

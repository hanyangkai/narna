import type { ReactNode } from "react";
import { Icon } from "./Icon";
import { chartName } from "./GridEditor";
import { textHeight } from "./draw";
import { boundsOf, CHARTS, copied, hasWords, isBox, moved, newId, NOTE_COLORS, SHAPES, union, withGroups, type Box, type CanvasDoc, type ChartType, type Item, type Page, type Theme } from "./model";
import type { W } from "./text";

const TOKENS = ["$ink", "$muted", "$accent", "$soft", "$on", "$bg", "$line"] as const;
const MORE = ["#d92d20", "#f47230", "#f2a600", "#00a884", "#257de0", "#6a4ce2", "#ffffff", "#000000"];

export function Colors({ label, value, theme, none, extra = [], onPick, w }: { label: string; value: string; theme: Theme; none?: boolean; extra?: string[]; onPick: (color: string) => void; w: W }) {
  const all = [...TOKENS.filter((token) => !extra.length || token === "$soft" || token === "$accent"), ...extra, ...(extra.length ? [] : MORE)].filter((name, n, rows) => { const hex = (row: string) => (row.startsWith("$") ? theme[row.slice(1) as keyof Theme] : row).toLowerCase(); return name === value || !rows.some((row, k) => hex(row) === hex(name) && (row === value || k < n)); });
  return (
    <div className="bd-field" role="group" aria-label={label}><span>{label}</span>
      <div className="bd-colors">
        {none && <button type="button" className={`bd-color is-none${value === "none" ? " is-on" : ""}`} title={w.noColor} aria-label={w.noColor} aria-pressed={value === "none"} onClick={() => onPick("none")} />}
        {all.map((name) => { const hex = name.startsWith("$") ? theme[name.slice(1) as keyof Theme] : name; return <button key={name} type="button" className={`bd-color${value === name ? " is-on" : ""}`} style={{ background: hex }} title={hex} aria-label={`${label} ${hex}`} aria-pressed={value === name} onClick={() => onPick(name)} />; })}
        <label className="bd-color is-other" title={w.otherColor}><input type="color" aria-label={`${label}: ${w.otherColor}`} value={value.startsWith("#") ? value : theme[value.slice(1) as keyof Theme] || "#000000"} onChange={(event) => onPick(event.target.value)} /></label>
      </div>
    </div>
  );
}

const Toggle = ({ on, label, onClick, children }: { on?: boolean; label: string; onClick: () => void; children: ReactNode }) => <button type="button" className={`bd-icon${on ? " is-on" : ""}`} aria-label={label} title={label} aria-pressed={on} onClick={onClick}>{children}</button>;

/** Everything that can be set for what is selected, or for the page when nothing is. */
export function Inspector({ page, doc, themes, free, speaker, picked, setPicked, w, onItems, onPage, onTheme, onGrid, onPicture }: {
  page: Page; doc: CanvasDoc; themes: Record<string, Theme>; free: boolean; speaker: boolean; picked: Set<string>; setPicked: (ids: Set<string>) => void; w: W;
  onItems: (items: Item[], key?: string) => void; onPage: (change: Partial<Page>, key?: string) => void; onTheme: (theme: Theme) => void; onGrid: (id: string) => void; onPicture: (id: string) => void;
}) {
  const theme = doc.theme;
  const items = page.items;
  const chosen = items.filter((item) => picked.has(item.id));
  const set = (change: object, only: (item: Item) => boolean = () => true, key = "") => onItems(items.map((item) => {
    if (!picked.has(item.id) || !only(item)) return item;
    const next = { ...item, ...change } as Item;
    return next.type === "text" && next.valign === "top" ? { ...next, h: Math.max(8, textHeight(next.text || " ", next.size, next.w, next.bold, next.italic)) } : next;
  }), key && `${key}${[...picked].join()}`);

  if (!chosen.length) {
    return (
      <aside className="bd-side is-page">
        <div className="bd-field"><span>{w.palette}</span>
          <div className="bd-themes">
            {Object.entries(themes).map(([name, row]) => (
              <button key={name} type="button" className={JSON.stringify(row) === JSON.stringify(theme) ? "is-on" : ""} onClick={() => onTheme(row)} style={{ background: row.bg, color: row.ink, borderColor: row.line }}>
                <i style={{ background: row.accent }} /><i style={{ background: row.soft }} />{(w as Record<string, string>)[name] || name}
              </button>
            ))}
          </div>
        </div>
        {!free && <Colors label={w.background} value={page.bg} theme={theme} onPick={(bg) => onPage({ bg }, "bg")} w={w} />}
        {speaker && <label className="bd-field">{w.notes}<textarea rows={6} value={page.notes} placeholder={w.notesHint} onChange={(event) => onPage({ notes: event.target.value }, `notes${page.id}`)} /></label>}
      </aside>
    );
  }

  const one = chosen.length === 1 ? chosen[0] : undefined;
  const words = chosen.filter(hasWords);
  const first = words[0];
  const locked = chosen.every((item) => item.lock);
  const line = one?.type === "line" ? one : undefined;
  const order = (front: boolean) => { const rest = items.filter((item) => !picked.has(item.id)); onItems(front ? [...rest, ...chosen] : [...chosen, ...rest]); };

  /** Moves each selected thing, with a group as one thing. */
  const arrange = (to: (box: Box, all: Box, n: number, boxes: Box[]) => [number, number], sort: "x" | "y" = "x") => {
    const things = new Map<string, Item[]>();
    chosen.filter((item) => !item.lock).forEach((item) => { const id = item.group || item.id; things.set(id, [...(things.get(id) || []), item]); });
    const rows = [...things.values()].map((group) => ({ group, box: union(group.map((item) => boundsOf(item))) })).sort((a, b) => a.box[sort] - b.box[sort]);
    const all = rows.length === 1 && !free ? { x: 0, y: 0, w: doc.w, h: doc.h } : union(rows.map((row) => row.box));
    const by = new Map<string, [number, number]>();
    rows.forEach((row, n) => { const [x, y] = to(row.box, all, n, rows.map((item) => item.box)); row.group.forEach((item) => by.set(item.id, [x - row.box.x, y - row.box.y])); });
    onItems(items.map((item) => { const step = by.get(item.id); return step ? moved(item, step[0], step[1]) : item; }));
  };
  const spread = (axis: "x" | "y") => {
    const side = axis === "x" ? "w" : "h";
    arrange((box, all, n, boxes) => {
      const gap = (all[side] - boxes.reduce((sum, row) => sum + row[side], 0)) / (boxes.length - 1);
      const at = all[axis] + boxes.slice(0, n).reduce((sum, row) => sum + row[side] + gap, 0);
      return axis === "x" ? [at, box.y] : [box.x, at];
    }, axis);
  };

  return (
    <aside className="bd-side">
      <div className="bd-tools">
        <Toggle label={w.copy} onClick={() => { const more = copied(chosen, 20, 20); onItems([...items, ...more]); setPicked(new Set(more.map((item) => item.id))); }}><Icon name="copy" /></Toggle>
        <Toggle label={w.front} onClick={() => order(true)}><Icon name="front" /></Toggle>
        <Toggle label={w.behind} onClick={() => order(false)}><Icon name="behind" /></Toggle>
        <Toggle label={locked ? w.unlock : w.lock} on={locked} onClick={() => onItems(items.map((item) => { if (!picked.has(item.id)) return item; const next = { ...item, lock: true }; if (locked) delete (next as Item).lock; return next; }))}><Icon name="lock" /></Toggle>
        {(chosen.length > 1 || one?.group) && <Toggle label={chosen[0].group && chosen.every((item) => item.group === chosen[0].group) ? w.ungroup : w.group} on={Boolean(chosen[0].group && chosen.every((item) => item.group === chosen[0].group))} onClick={() => {
          const undo = chosen[0].group && chosen.every((item) => item.group === chosen[0].group);
          const group = newId("g");
          onItems(items.map((item) => { if (!picked.has(item.id)) return item; const next = { ...item, group }; if (undo) delete (next as Item).group; return next; }));
          if (!undo) setPicked(withGroups(items, picked));
        }}><Icon name="group" /></Toggle>}
        <Toggle label={w.remove} onClick={() => window.dispatchEvent(new KeyboardEvent("keydown", { key: "Delete" }))}><Icon name="bin" /></Toggle>
      </div>

      {first && !locked && <>
        <div className="bd-field"><span>{w.size}</span>
          <div className="bd-tools">
            <Toggle label={`${w.size} -`} onClick={() => set({ size: Math.max(8, Math.round(first.size * 0.88)) }, hasWords)}><Icon name="minus" /></Toggle>
            <input className="bd-number" type="number" min={6} max={400} aria-label={w.size} value={Math.round(first.size)} onChange={(event) => Number(event.target.value) >= 6 && set({ size: Math.min(400, Number(event.target.value)) }, hasWords, "size")} />
            <Toggle label={`${w.size} +`} onClick={() => set({ size: Math.min(400, Math.ceil(first.size * 1.12)) }, hasWords)}><Icon name="plus" /></Toggle>
            <Toggle label={w.bold} on={first.bold} onClick={() => set({ bold: !first.bold }, hasWords)}><b>B</b></Toggle>
            <Toggle label={w.italic} on={first.italic} onClick={() => set({ italic: !first.italic }, hasWords)}><i>I</i></Toggle>
          </div>
        </div>
        <div className="bd-tools">
          {(["left", "center", "right"] as const).map((align) => <Toggle key={align} label={w[align]} on={first.align === align} onClick={() => set({ align }, hasWords)}><Icon name={align} /></Toggle>)}
          <span className="bd-gap" />
          {(["top", "middle", "bottom"] as const).map((valign) => <Toggle key={valign} label={w[valign]} on={first.valign === valign} onClick={() => set({ valign }, hasWords)}><Icon name={`v${valign}`} /></Toggle>)}
        </div>
        <Colors label={w.color} value={first.color} theme={theme} onPick={(color) => set({ color }, hasWords, "color")} w={w} />
      </>}

      {!locked && chosen.some((item) => item.type === "note") && <Colors label={w.fill} value={(chosen.find((item) => item.type === "note") as { fill: string }).fill} theme={theme} extra={NOTE_COLORS} onPick={(fill) => set({ fill }, (item) => item.type === "note", "fill")} w={w} />}
      {!locked && chosen.some((item) => item.type === "shape" || item.type === "frame") && <Colors label={w.fill} none value={(chosen.find((item) => item.type === "shape" || item.type === "frame") as { fill: string }).fill} theme={theme} onPick={(fill) => set({ fill }, (item) => item.type === "shape" || item.type === "frame", "fill")} w={w} />}
      {!locked && one?.type === "shape" && <>
        <label className="bd-field">{w.shapeKind}<select value={one.shape} onChange={(event) => set({ shape: event.target.value })}>{SHAPES.map((name) => <option key={name} value={name}>{w[name]}</option>)}</select></label>
        <Colors label={w.stroke} none value={one.stroke} theme={theme} onPick={(stroke) => set({ stroke, width: one.width || 2 }, undefined, "stroke")} w={w} />
      </>}
      {!locked && one?.type === "frame" && <label className="bd-field">{w.name}<input value={one.text} maxLength={120} onChange={(event) => set({ text: event.target.value }, undefined, "name")} /></label>}
      {!locked && line && <>
        <label className="bd-field">{w.lineText}<input value={line.text} maxLength={120} onChange={(event) => set({ text: event.target.value }, undefined, "line")} /></label>
        <label className="bd-field">{w.head}<select value={line.head} onChange={(event) => set({ head: event.target.value })}><option value="none">{w.headNone}</option><option value="end">{w.headEnd}</option><option value="both">{w.headBoth}</option></select></label>
        <label className="bd-check"><input type="checkbox" checked={line.dash} onChange={(event) => set({ dash: event.target.checked })} />{w.dash}</label>
      </>}
      {!locked && one && (one.type === "line" || one.type === "pen" || (one.type === "shape" && one.stroke !== "none")) && <label className="bd-field">{w.width}<input type="range" min={1} max={24} step={0.5} value={Math.min(24, one.width)} onChange={(event) => set({ width: Number(event.target.value) }, undefined, "width")} /></label>}
      {!locked && one && (one.type === "line" || one.type === "pen" || one.type === "table") && <Colors label={one.type === "table" ? w.color : w.stroke} value={one.color} theme={theme} onPick={(color) => set({ color }, undefined, "color")} w={w} />}
      {!locked && one?.type === "image" && <>
        <button type="button" className="bd-button" onClick={() => onPicture(one.id)}><Icon name="image" size={16} />{w.replace}</button>
        <div className="bd-tools"><button type="button" className={`bd-button${one.fit === "cover" ? " is-on" : ""}`} aria-pressed={one.fit === "cover"} onClick={() => set({ fit: "cover" })}>{w.crop}</button><button type="button" className={`bd-button${one.fit === "contain" ? " is-on" : ""}`} aria-pressed={one.fit === "contain"} onClick={() => set({ fit: "contain" })}>{w.whole}</button></div>
        <label className="bd-field">{w.radius}<input type="range" min={0} max={Math.round(Math.min(400, Math.min(one.w, one.h) / 2))} value={one.radius} onChange={(event) => set({ radius: Number(event.target.value) }, undefined, "radius")} /></label>
        <label className="bd-field">{w.alt}<input value={one.alt} maxLength={200} onChange={(event) => set({ alt: event.target.value }, undefined, "alt")} /></label>
      </>}
      {!locked && one?.type === "chart" && <label className="bd-field">{w.chartKind}<select value={one.chart.type} onChange={(event) => set({ chart: { ...one.chart, type: event.target.value as ChartType } })}>{CHARTS.map((name) => <option key={name} value={name}>{chartName(name, w)}</option>)}</select></label>}
      {!locked && (one?.type === "chart" || one?.type === "table") && <>
        <button type="button" className="bd-button is-main" onClick={() => onGrid(one.id)}><Icon name="edit" size={16} />{one.type === "chart" ? w.editData : w.editTable}</button>
        <label className="bd-field">{w.size}<input type="range" min={8} max={48} value={one.size} onChange={(event) => set({ size: Number(event.target.value) }, undefined, "size")} /></label>
      </>}
      {!locked && (chosen.length > 1 || (!free && one && isBox(one))) && <div className="bd-field"><span>{w.align}</span>
        <div className="bd-tools">
          <Toggle label={`${w.align}: ${w.left}`} onClick={() => arrange((box, all) => [all.x, box.y])}><Icon name="left" /></Toggle>
          <Toggle label={`${w.align}: ${w.center}`} onClick={() => arrange((box, all) => [all.x + (all.w - box.w) / 2, box.y])}><Icon name="center" /></Toggle>
          <Toggle label={`${w.align}: ${w.right}`} onClick={() => arrange((box, all) => [all.x + all.w - box.w, box.y])}><Icon name="right" /></Toggle>
          <Toggle label={`${w.align}: ${w.top}`} onClick={() => arrange((box, all) => [box.x, all.y])}><Icon name="vtop" /></Toggle>
          <Toggle label={`${w.align}: ${w.middle}`} onClick={() => arrange((box, all) => [box.x, all.y + (all.h - box.h) / 2])}><Icon name="vmiddle" /></Toggle>
          <Toggle label={`${w.align}: ${w.bottom}`} onClick={() => arrange((box, all) => [box.x, all.y + all.h - box.h])}><Icon name="vbottom" /></Toggle>
        </div>
        {chosen.length > 2 && <div className="bd-tools"><button type="button" className="bd-button" onClick={() => spread("x")}>{w.spreadAcross}</button><button type="button" className="bd-button" onClick={() => spread("y")}>{w.spreadDown}</button></div>}
      </div>}
    </aside>
  );
}

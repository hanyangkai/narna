import { useEffect, useMemo, useRef, useState } from "react";
import { Marks } from "./Marks";
import { chartOps, type Hit } from "./draw";
import type { Chart, Theme } from "./model";

/** A chart that fills its card, with the figures under the pointer. */
export function ChartView({ chart, theme, lang, label }: { chart: Chart; theme: Theme; lang: string; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(0);
  const [on, setOn] = useState<Hit | null>(null);
  useEffect(() => {
    const watch = new ResizeObserver(([entry]) => setWide(Math.floor(entry.contentRect.width)));
    watch.observe(box.current!);
    return () => watch.disconnect();
  }, []);
  const small = chart.type === "donut" && wide < 340 * 1.25;
  const tall = chart.type === "hbar" ? Math.max(200, chart.labels.length * (chart.series.length > 1 ? 22 * chart.series.length + 14 : 34) + 40) : small ? 240 + Math.min(6, chart.labels.length) * 26 : 270;
  const { ops, hits } = useMemo(() => (wide ? chartOps(chart, { x: 0, y: 0, w: wide, h: tall }, 13, theme, theme.bg, lang) : { ops: [], hits: [] }), [chart, wide, tall, theme, lang]);
  useEffect(() => setOn(null), [chart]);
  const look = (event: { clientX: number; clientY: number }) => {
    const at = box.current!.getBoundingClientRect();
    const [x, y] = [event.clientX - at.left, event.clientY - at.top];
    setOn(hits.find((hit) => x >= hit.x && x <= hit.x + hit.w && y >= hit.y - 10 && y <= hit.y + hit.h + 10) || null);
  };
  return (
    <div ref={box} className="bd-chart" style={{ height: tall }} onPointerMove={look} onPointerDown={look} onPointerLeave={() => setOn(null)}>
      <svg width={wide} height={tall} role="img" aria-label={label}>
        {on && !on.dots && on.label && <rect x={on.x} y={on.y} width={on.w} height={on.h} fill={theme.ink} opacity={0.05} />}
        {on?.dots && <line x1={on.x + on.w / 2} x2={on.x + on.w / 2} y1={on.y} y2={on.y + on.h} stroke={theme.muted} strokeWidth={1} />}
        <Marks ops={ops} />
        {on?.dots?.map(([x, y, hue], n) => <circle key={n} cx={x} cy={y} r={5} fill={hue} stroke={theme.bg} strokeWidth={2} />)}
      </svg>
      {on && <div className="bd-tip" style={{ left: Math.max(4, Math.min(wide - 184, on.x + on.w / 2 + 12)), top: Math.max(0, Math.min(tall - 60, on.y)) }}>
        {on.label && <strong>{on.label}</strong>}
        {on.rows.map((row) => <span key={row.name}><i style={{ background: row.color }} />{row.name}<b>{row.value}</b></span>)}
      </div>}
    </div>
  );
}

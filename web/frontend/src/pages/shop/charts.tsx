import { useState } from "react";
import { motion } from "motion/react";
import { EASE, useEased } from "../../components/fx/easing";
import { channelColor, channelLabel, fmtDay, vndShort, type Granularity, type SeriesPoint } from "./crmApi";

/** Revenue-per-bucket bar chart (pure CSS, scales to any width, tap/hover a bar for its numbers). */
export function RevenueBars({ series, granularity, lang = "en", money }: { series: SeriesPoint[]; granularity: Granularity; lang?: "vi" | "en"; money?: (n: number) => string }) {
  const en = lang === "en";
  const [sel, setSel] = useState<number | null>(null);
  const max = Math.max(1, ...series.map((s) => s.revenue));
  const shown = sel !== null ? series[sel] : null;
  const amount = (n: number) => (money ? money(n) : vndShort(n));
  const label = (s: SeriesPoint) => (granularity === "week" ? `${en ? "Week" : "Tuần"} ${fmtDay(s.bucket)}` : fmtDay(s.bucket, granularity));
  return (
    <div className="crm-chart">
      <div className="crm-chart-read" aria-live="polite">
        {shown ? (
          <>
            <strong>{label(shown)}</strong> · {amount(shown.revenue)} · {shown.orders} {en ? "orders" : "đơn"}
          </>
        ) : (
          <span className="shop-muted">{en ? "Tap a bar for details" : "Chạm vào cột để xem chi tiết"}</span>
        )}
      </div>
      <div className="crm-bars" role="img" aria-label={en ? "Revenue over time" : "Biểu đồ doanh thu theo thời gian"}>
        {series.map((s, i) => {
          const chans = Object.entries(s.by_channel);
          return (
            <button
              type="button"
              key={s.bucket}
              className={`crm-bar-col ${sel === i ? "crm-bar-sel" : ""}`}
              title={`${label(s)}: ${amount(s.revenue)} (${s.orders} ${en ? "orders" : "đơn"})`}
              onClick={() => setSel(sel === i ? null : i)}
              onMouseEnter={() => setSel(i)}
            >
              <motion.span className="crm-bar" initial={{ height: 0 }} animate={{ height: `${Math.max((s.revenue / max) * 100, s.revenue ? 2 : 0)}%` }} transition={{ duration: 0.7, ease: [...EASE], delay: Math.min(i * 0.012, 0.5) }}>
                {chans.map(([ch, v]) => (
                  <span key={ch} style={{ height: `${(v.revenue / Math.max(s.revenue, 1)) * 100}%`, background: channelColor(ch) }} />
                ))}
              </motion.span>
            </button>
          );
        })}
      </div>
      <div className="crm-axis">
        <span>{series.length ? fmtDay(series[0].bucket, granularity) : ""}</span>
        <span>{series.length > 2 ? fmtDay(series[Math.floor(series.length / 2)].bucket, granularity) : ""}</span>
        <span>{series.length ? fmtDay(series[series.length - 1].bucket, granularity) : ""}</span>
      </div>
    </div>
  );
}

export function ChannelLegend({ channels, lang = "en" }: { channels: string[]; lang?: "vi" | "en" }) {
  return (
    <div className="crm-legend">
      {channels.map((c) => (
        <span key={c}>
          <i style={{ background: channelColor(c) }} />
          {channelLabel(c, lang)}
        </span>
      ))}
    </div>
  );
}

export function HBar({ label, value, max, color = "#00a9bd", right, sub }: { label: string; value: number; max: number; color?: string; right: string; sub?: string }) {
  return (
    <div className="crm-hbar">
      <div className="crm-hbar-top">
        <span className="shop-clip">{label}</span>
        <strong>{right}</strong>
      </div>
      <div className="shop-bar">
        <motion.div className="shop-bar-fill" initial={{ width: 0 }} whileInView={{ width: `${max ? Math.max((value / max) * 100, value ? 2 : 0) : 0}%` }} viewport={{ once: true }} transition={{ duration: 0.8, ease: [...EASE] }} style={{ background: color }} />
      </div>
      {sub && <small className="shop-muted">{sub}</small>}
    </div>
  );
}

/** Two-part proportion bar (e.g. new vs returning, auto vs human). */
export function SplitBar({ a, b, aLabel, bLabel, aColor = "#0e4a5c", bColor = "#00a9bd" }: { a: number; b: number; aLabel: string; bLabel: string; aColor?: string; bColor?: string }) {
  const total = a + b;
  const pa = total ? (a / total) * 100 : 0;
  return (
    <div>
      <div className="crm-split" role="img" aria-label={`${aLabel} ${a}, ${bLabel} ${b}`}>
        <span style={{ width: `${pa}%`, background: aColor }} />
        <span style={{ width: `${total ? 100 - pa : 0}%`, background: bColor }} />
      </div>
      <div className="crm-split-legend">
        <span>
          <i style={{ background: aColor }} />
          {aLabel}: <strong>{a.toLocaleString("vi-VN")}</strong>
        </span>
        <span>
          <i style={{ background: bColor }} />
          {bLabel}: <strong>{b.toLocaleString("vi-VN")}</strong>
        </span>
      </div>
    </div>
  );
}

export function Ring({ percent, label, color = "#16a34a" }: { percent: number; label: string; color?: string }) {
  const p = Math.min(Math.max(percent, 0), 100);
  const drawn = useEased(p);
  return (
    <div className="crm-ring" style={{ background: `conic-gradient(${color} ${drawn * 3.6}deg, #e2e8f0 0)` }} role="img" aria-label={`${label}: ${p}%`}>
      <div>
        <strong>{Math.round(drawn)}%</strong>
        <small>{label}</small>
      </div>
    </div>
  );
}

export function MiniBars({ items }: { items: { label: string; value: number }[] }) {
  const max = Math.max(1, ...items.map((i) => i.value));
  return (
    <div className="crm-mini">
      {items.map((i) => (
        <div key={i.label} title={`${i.label}: ${i.value.toLocaleString("vi-VN")}`}>
          <span style={{ height: `${(i.value / max) * 100}%` }} />
          <small>{i.label.slice(5)}</small>
        </div>
      ))}
    </div>
  );
}

import { useEffect, useState, type ReactNode } from "react";
import { CHANNELS, ShopApiError, type PlatformKey } from "./shopApi";

export type Lang = "vi" | "en";

export function t(lang: Lang, vi: string, en: string) {
  return lang === "en" ? en : vi;
}

export function Card({ title, actions, children, className = "" }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`shop-card ${className}`}>
      {(title || actions) && (
        <header className="shop-card-head">
          {title && <h3>{title}</h3>}
          {actions && <div className="shop-card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Badge({ tone = "muted", children }: { tone?: "ok" | "warn" | "bad" | "info" | "muted"; children: ReactNode }) {
  return <span className={`shop-badge shop-badge-${tone}`}>{children}</span>;
}

export function Notice({ kind, children, onClose }: { kind: "error" | "ok" | "info"; children: ReactNode; onClose?: () => void }) {
  return (
    <div className={`shop-notice shop-notice-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <span>{children}</span>
      {onClose && (
        <button type="button" className="shop-x" aria-label="Đóng" onClick={onClose}>
          ✕
        </button>
      )}
    </div>
  );
}

export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <label className="shop-field">
      <span className="shop-field-label">{label}</span>
      {children}
      {hint && <span className="shop-field-hint">{hint}</span>}
    </label>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | null; error: string | null; status: number | null; loading: boolean; reload: () => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    fn()
      .then((d) => alive && (setData(d), setError(null), setStatus(null)))
      .catch((e: unknown) => alive && (setError(e instanceof Error ? e.message : String(e)), setStatus(e instanceof ShopApiError ? e.status : null)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, status, loading, reload: () => setTick((t) => t + 1) };
}

export function errMsg(e: unknown): string {
  return e instanceof Error ? e.message : String(e);
}

export function ChannelBadge({ platform }: { platform: string | null | undefined }) {
  const meta = platform ? CHANNELS[platform as PlatformKey] : undefined;
  if (!meta) return null;
  return (
    <span className={`shop-chbadge shop-chbadge-${platform}`} title={meta.label}>
      <span aria-hidden>{meta.icon}</span> {meta.label}
    </span>
  );
}

export function ChannelFilter({ value, onChange, label = "Lọc theo kênh", only, allLabel = "Tất cả kênh" }: { value: string; onChange: (v: string) => void; label?: string; only?: PlatformKey[]; allLabel?: string }) {
  const keys = (only ?? (Object.keys(CHANNELS) as PlatformKey[]));
  return (
    <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{allLabel}</option>
      {keys.map((k) => (
        <option key={k} value={k}>
          {CHANNELS[k].icon} {CHANNELS[k].label}
        </option>
      ))}
    </select>
  );
}

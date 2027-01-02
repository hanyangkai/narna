/** Usage meters and the monthly reset shown on the billing page. */

export type UsageMeter = {
  id: "turns" | "adqa" | "events" | "gu";
  used: number;
  limit: number | null;
};

export function usagePercent(used: number, limit: number | null | undefined): number | null {
  if (limit == null || limit <= 0) return null;
  const safeUsed = Number.isFinite(used) ? Math.max(0, used) : 0;
  return Math.min(100, Math.round((safeUsed / limit) * 100));
}

/** Quotas reset when the UTC calendar month changes. */
export function nextUsageReset(now: Date = new Date()): Date {
  return new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() + 1, 1));
}

export function planPriceUsd(plan: string, seats: number, prices: Record<string, number>): number {
  const key = plan === "pro" ? "cloud" : plan;
  const unit = prices[key] ?? 0;
  if (key === "team") return unit * Math.max(1, seats);
  return unit;
}

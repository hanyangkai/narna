import { getKey, ShopApiError } from "./shopApi";

const API_BASE = import.meta.env.VITE_API_URL || "";

export const CHANNEL_LABEL: Record<string, string> = {
  messenger: "Messenger",
  instagram: "Instagram",
  zalo: "Zalo OA",
  zalo_oa: "Zalo OA",
  threads: "Threads",
  tiktok_shop: "TikTok Shop",
  shopee: "Shopee",
  lazada: "Lazada",
  app: "App chia sẻ",
  unknown: "Khác",
};
export const channelLabel = (c: string, lang: "vi" | "en" = "vi"): string =>
  lang === "en" && (c === "unknown" || c === "app") ? (c === "app" ? "Shared app" : "Other") : CHANNEL_LABEL[c] ?? c;

export const CHANNEL_COLOR: Record<string, string> = {
  messenger: "#2563eb",
  instagram: "#db2777",
  zalo_oa: "#0891b2",
  threads: "#475569",
  tiktok_shop: "#111827",
  shopee: "#ea580c",
  lazada: "#7c3aed",
};
export const channelColor = (c: string): string => CHANNEL_COLOR[c] ?? "#64748b";

export const PAYMENT_LABEL: Record<string, string> = { paid: "Đã thanh toán", unpaid: "Chưa thanh toán", cod: "COD chờ thu", partial: "Thanh toán một phần", refunded: "Đã hoàn tiền" };
export const METHOD_LABEL: Record<string, string> = { vietqr: "VietQR", bank_transfer: "Chuyển khoản", cod: "COD", cash: "Tiền mặt", momo: "MoMo", zalopay: "ZaloPay", card: "Thẻ", marketplace: "Sàn TMĐT", unknown: "Chưa rõ" };
export const SHIPPING_LABEL: Record<string, string> = { pending: "Chờ xử lý", packed: "Đã đóng gói", in_transit: "Đang giao", delivered: "Đã giao", returned: "Hoàn hàng", failed: "Giao thất bại", unknown: "Chưa rõ" };
export const SEGMENT_LABEL: Record<string, string> = { new: "Mới", returning: "Quay lại", vip: "VIP", unpaid: "Chưa thanh toán", inactive: "Lâu không mua", lead: "Tiềm năng" };
const PAYMENT_EN: Record<string, string> = { paid: "Paid", unpaid: "Unpaid", cod: "COD pending", partial: "Partially paid", refunded: "Refunded" };
const METHOD_EN: Record<string, string> = { vietqr: "VietQR", bank_transfer: "Bank transfer", cod: "COD", cash: "Cash", momo: "MoMo", zalopay: "ZaloPay", card: "Card", marketplace: "Marketplace", unknown: "Unknown" };
const SHIPPING_EN: Record<string, string> = { pending: "Pending", packed: "Packed", in_transit: "In transit", delivered: "Delivered", returned: "Returned", failed: "Delivery failed", unknown: "Unknown" };
const SEGMENT_EN: Record<string, string> = { new: "New", returning: "Returning", vip: "VIP", unpaid: "Unpaid", inactive: "Inactive", lead: "Lead" };
export const paymentLabel = (s: string, lang: "vi" | "en" = "vi") => (lang === "en" ? PAYMENT_EN[s] : PAYMENT_LABEL[s]) ?? s;
export const methodLabel = (s: string, lang: "vi" | "en" = "vi") => (lang === "en" ? METHOD_EN[s] : METHOD_LABEL[s]) ?? s;
export const shippingLabel = (s: string, lang: "vi" | "en" = "vi") => (lang === "en" ? SHIPPING_EN[s] : SHIPPING_LABEL[s]) ?? s;
export const segmentLabel = (s: string, lang: "vi" | "en" = "vi") => (lang === "en" ? SEGMENT_EN[s] : SEGMENT_LABEL[s]) ?? s;

export type Delta = number | null;
export type Kpis = {
  revenue: number;
  orders: number;
  avg_order_value: number;
  canceled_orders: number;
  conversations: number;
  converted: number;
  conversion_rate: number;
  new_customers: number;
  returning_customers: number;
  new_revenue: number;
  returning_revenue: number;
  repeat_rate: number;
  new_contacts: number;
  phones_captured: number;
  emails_captured: number;
  delta_pct: Record<string, Delta>;
};
export type SeriesPoint = { bucket: string; revenue: number; orders: number; by_channel: Record<string, { revenue: number; orders: number }> };
export type ChannelRow = { channel: string; revenue: number; orders: number; avg_order_value: number; revenue_share_pct: number; conversations: number; converted: number; conversion_rate: number };
export type RespStat = { n: number; median_seconds: number | null; avg_seconds: number | null };
export type Dashboard = {
  schema_version: number;
  mode: "mock" | "live";
  is_empty: boolean;
  range: { from: string; to: string; days: number; granularity: Granularity };
  kpis: Kpis;
  series: SeriesPoint[];
  by_channel: ChannelRow[];
  conversion: { conversations: number; converted: number; conversion_rate: number };
  top_products: { name: string; qty: number; revenue: number; orders: number }[];
  customers: { new_customers: number; returning_customers: number; new_revenue: number; returning_revenue: number; repeat_rate: number };
  receivables: { unpaid_orders: number; unpaid_amount: number; cod_orders: number; cod_amount: number; total_outstanding: number; unknown_payment_orders: number };
  payments: { vietqr_received_amount: number; vietqr_received_count: number; total_received_amount: number; total_received_count: number; by_method: { method: string; amount: number; count: number }[] };
  shipping: { counts: Record<string, number>; total: number; inferred: number };
  bot: { customer_messages: number; bot_replies: number; human_replies: number; auto_rate: number; needs_human_now: number; response_time: { bot: RespStat; human: RespStat } };
  quota: {
    plan: string;
    session?: { percent: number; reset_at: string | null; exhausted: boolean };
    week?: { percent: number; reset_at: string | null; exhausted: boolean; key: string };
    percent: number;
    exhausted: boolean;
    warned?: boolean;
    has_extra?: boolean;
    renewal_at?: string | null;
    period?: string;
    used?: number;
    limit?: number;
    remaining?: number;
  };
  quota_history: { period: string; ai_replies: number }[];
  followups: { open: number; due: number };
  currency?: string;
  timezone?: string;
};
export type Granularity = "day" | "week" | "month";

export type CustomerRow = {
  id: number;
  display_name: string;
  phone: string;
  email: string;
  channels: string[];
  tags: string[];
  segments: string[];
  orders: number;
  canceled_orders: number;
  ltv: number;
  avg_order_value: number;
  collected: number;
  outstanding: number;
  first_seen_at: string | null;
  last_activity_at: string | null;
  last_order_at: string | null;
  open_reminders: number;
  due_reminders: number;
  next_reminder_at: string | null;
};
export type CustomerList = { total: number; segment_counts: Record<string, number>; customers: CustomerRow[]; thresholds: { vip_min: number; inactive_days: number } };
export type OrderBrief = {
  id: number;
  created_at: string;
  status: string;
  total: number;
  channel: string;
  items: { name: string; qty: number; unit_price: number | null }[];
  payment_status: string | null;
  payment_method: string | null;
  paid_amount: number;
  shipping_status: string | null;
  carrier: string | null;
  tracking_code: string | null;
};
export type Note = { id: number; text: string; created_at: string };
export type Reminder = { id: number; customer_id: number; text: string; due_at: string; done_at: string | null; overdue: boolean; customer_name?: string };
export type Followup = {
  customer_id: number;
  name: string;
  phone: string;
  channel: string;
  conversation_id: number | null;
  reason: "waiting" | "draft" | "asked" | "unpaid" | "aftercare" | "rebuy";
  key: string;
  asked: string[];
  last_customer_message: string;
  last_customer_at: string | null;
  order: { id: number; created_at: string; items: string; total: number; outstanding: number } | null;
  suggested_text: string;
  send: { allowed: boolean; why: string | null; until: string | null; capped?: boolean };
  auto_at?: string | null;
};
export type FollowupResult = { customer_id: number; key: string; status: "sent" | "skipped" | "failed"; detail: string };
export type FollowupSent = { id: number; customer_id: number; name: string; reason: Followup["reason"]; mode: "auto" | "manual"; approved_by: string; text: string; status: "sending" | "sent" | "skipped" | "failed" | "unknown"; detail: string; at: string };
export type FollowupSettings = { auto_on: boolean; changed_by: string; changed_at: string | null };

/** How long the messaging window stays open: "còn 3 giờ 20 phút". */
export function timeLeft(until: string, now: number, lang: "vi" | "en"): string {
  const min = Math.floor((new Date(until).getTime() - now) / 60000);
  if (min <= 0) return lang === "en" ? "window closed" : "đã hết hạn";
  const h = Math.floor(min / 60), m = min % 60;
  const parts = lang === "en" ? [h && `${h}h`, m && `${m}m`] : [h && `${h} giờ`, m && `${m} phút`];
  const text = parts.filter(Boolean).join(" ");
  return lang === "en" ? `${text} left` : `còn ${text}`;
}

/** Splits what the owner approved into requests the server accepts. */
export function chunks<T>(items: T[], size: number): T[][] {
  return Array.from({ length: Math.ceil(items.length / size) }, (_, i) => items.slice(i * size, (i + 1) * size));
}
export type FollowupList = { total: number; counts: Record<Followup["reason"], number>; sendable: number; no_contact_tag: string; followups: Followup[] };
export type CustomerDetail = CustomerRow & {
  asked?: string[];
  identities: { id: number; kind: string; channel: string | null; value: string }[];
  notes: Note[];
  reminders: Reminder[];
  recent_orders: OrderBrief[];
  merged_from: number[];
};
export type TimelineEvent = { type: "message" | "order" | "payment" | "shipment" | "note" | "reminder"; at: string; title: string; detail: string; [k: string]: unknown };

export function vndShort(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  const a = Math.abs(n);
  const f = (x: number, u: string) => `${(Math.round(x * 10) / 10).toLocaleString("vi-VN")} ${u}`;
  if (a >= 1e9) return f(n / 1e9, "tỷ");
  if (a >= 1e6) return f(n / 1e6, "tr");
  if (a >= 1e4) return f(n / 1e3, "k");
  return `${Math.round(n).toLocaleString("vi-VN")}đ`;
}

export function fmtDuration(sec: number | null | undefined, lang: "vi" | "en" = "vi"): string {
  if (sec === null || sec === undefined) return "—";
  if (sec < 60) return `${Math.round(sec)} ${lang === "en" ? "sec" : "giây"}`;
  if (sec < 3600) return `${Math.round(sec / 60)} ${lang === "en" ? "min" : "phút"}`;
  return `${(Math.round((sec / 3600) * 10) / 10).toLocaleString(lang === "en" ? "en-US" : "vi-VN")} ${lang === "en" ? "hr" : "giờ"}`;
}

export function shopToday(tz = "Asia/Ho_Chi_Minh"): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date());
  } catch {
    return new Date(Date.now() + 7 * 3600e3).toISOString().slice(0, 10);
  }
}

export function shopDaysAgo(n: number, tz = "Asia/Ho_Chi_Minh"): string {
  const [y, m, d] = shopToday(tz).split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d - n));
  return dt.toISOString().slice(0, 10);
}

export const vnToday = (): string => shopToday();
export const vnDaysAgo = (n: number): string => shopDaysAgo(n);

export const fmtDay = (iso: string, gran: Granularity = "day"): string => {
  const [y, m, d] = iso.split("-");
  return gran === "month" ? `${m}/${y}` : `${d}/${m}`;
};

export async function downloadCsv(path: string, filename: string): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/shop${path}`, { headers: { Authorization: `Bearer ${getKey()}` } });
  if (!res.ok) throw new ShopApiError(res.status, "Không tải được file CSV");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

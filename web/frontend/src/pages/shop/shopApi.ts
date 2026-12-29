export const API_BASE = import.meta.env.VITE_API_URL || "";

export const KEY_STORAGE = "uap_api_key";
export const SHOP_STORAGE = "nana_shop_id";

export class ShopApiError extends Error {
  status: number;
  code?: string;
  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export function getKey(): string {
  return localStorage.getItem(KEY_STORAGE) || "";
}

export function notifySocialChannels(): void {
  window.dispatchEvent(new Event("narna-social-channels"));
}

export async function api<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${getKey()}` };
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  const res = await fetch(`${API_BASE}/v1/shop${path}`, { ...init, headers: { ...headers, ...(init.headers as object) }, body });
  if (!res.ok) {
    let detail = res.statusText;
    let code: string | undefined;
    try {
      const j = await res.json();
      detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
      code = j.code;
    } catch {
      /* non-JSON error */
    }
    throw new ShopApiError(res.status, detail, code);
  }
  const ct = res.headers.get("content-type") || "";
  return (ct.includes("json") ? res.json() : res.text()) as Promise<T>;
}

export async function downloadOrdersCsv(shopId: number): Promise<void> {
  const res = await fetch(`${API_BASE}/v1/shop/shops/${shopId}/orders.csv`, {
    headers: { Authorization: `Bearer ${getKey()}` },
  });
  if (!res.ok) throw new ShopApiError(res.status, "Không tải được file CSV");
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = `don-hang-${shopId}.csv`;
  a.click();
  URL.revokeObjectURL(url);
}

export type ShopSummary = {
  id: number;
  name: string;
  preset: string;
  plan: string;
  effective_plan: string;
  plan_name: string;
  plan_expires_at: string | null;
  is_trial?: boolean;
  language?: string;
  currency?: string;
  timezone?: string;
};

export type QuotaWindow = {
  percent: number;
  reset_at: string | null;
  exhausted: boolean;
  key?: string;
};

export type Quota = {
  plan: string;
  /** Present only when the backend returns Claude-style session metering. */
  session?: QuotaWindow;
  /** Present only when the backend returns weekly metering. */
  week?: QuotaWindow;
  percent: number;
  exhausted: boolean;
  warned: boolean;
  has_extra: boolean;
  renewal_at: string | null;
  period?: string;
  used?: number;
  limit?: number;
  remaining?: number;
  free_limit?: number;
  free_remaining?: number;
  credits?: number;
};

/** True when the API returned a real session/week window (not legacy monthly %). */
export function hasQuotaWindow(window: QuotaWindow | null | undefined): window is QuotaWindow {
  return !!window && typeof window.percent === "number" && "reset_at" in window && "exhausted" in window;
}

export type ShopPlan = {
  key: string;
  name: string;
  price_usd_month: number;
  price_usd_year: number;
  max_pages: number;
  max_staff: number;
  usage_mult?: number;
  session_hours?: number;
  features: {
    ads: boolean;
    addons: boolean;
    vouchers?: boolean;
    points?: boolean;
    posts?: boolean;
    followups?: boolean;
    branded_footer?: boolean;
  };
  perks: string[];
  price_vnd_month?: number;
  price_vnd_year?: number;
};

export type PlansCatalogue = {
  plans: ShopPlan[];
  fx: { usd_vnd: number | null; round_to: number; configured?: boolean };
  fx_required?: boolean;
  payments_open: boolean;
  extra_usage_open: boolean;
  extra_packs?: { key: string; name: string; price_usd_cents: number; micros: number; price_vnd: number }[];
  trial_days: number;
  session_hours?: number;
  yearly_months_charged?: number;
  topup?: { open: boolean; retired?: boolean };
};

export type PageInfo = { id: number; page_id: string; name: string; status: string; token_last4: string };

export type Overview = {
  shop: ShopSummary;
  plan: ShopPlan;
  quota: Quota;
  today_orders: number;
  new_orders: number;
  needs_human: number;
  pages: PageInfo[];
  ad_account: { ad_account_id: string; name: string; currency: string; status: string } | null;
  mode: "mock" | "live";
};

export type Product = { name: string; price: number | null; old_price: number | null; unit: string; note: string; aliases: string[]; combos: { label: string; price: number }[]; stock: number | boolean | null; cost?: number | null; sku?: string };

export type Knowledge = {
  shop_name: string;
  business_type: "retail" | "service" | "creator";
  description: string;
  website: string;
  address: string;
  hotline: string;
  opening_hours: string;
  shipping_policy: string;
  payment_policy: string;
  return_policy: string;
  buyback_policy: string;
  consignment_policy: string;
  tone: string;
  greeting: string;
  products: Product[];
  promos: string[];
  faq: { q: string; a: string }[];
  [k: string]: unknown;
};

/** Where a Page's answers come from: its own confirmed profile, the shop's, or nothing yet. */
export type PageProfile = {
  page_pk: number;
  name: string;
  source: "own" | "shop" | "none";
  has_draft: boolean;
  draft_status: "" | "building" | "ready" | "failed";
  draft_note: string;
  confirmed_at: string | null;
};
export type PageProfileData = { profile: PageProfile; knowledge: Knowledge; draft: Knowledge | null };

export type Preset = { key: string; title: string; subtitle: string; page_id: string; page_url: string; primary: boolean };

export const vnd = (n: number | null | undefined): string =>
  n === null || n === undefined ? "—" : `${Math.round(n).toLocaleString("vi-VN")}đ`;

export const usd = (n: number | null | undefined): string => {
  if (n === null || n === undefined) return "—";
  const digits = Number.isInteger(n) ? 0 : 2;
  return `$${n.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: 2 })}`;
};

export const usageTone = (percent: number): "ok" | "warn" | "bad" =>
  percent >= 100 ? "bad" : percent >= 80 ? "warn" : "ok";

export const formatMoney = (n: number | null | undefined, currency = "VND", lang: "vi" | "en" = "vi"): string => {
  if (n === null || n === undefined) return "—";
  if ((currency || "VND") === "VND") return vnd(n);
  try {
    return new Intl.NumberFormat(lang === "en" ? "en-US" : "vi-VN", { style: "currency", currency }).format(n);
  } catch {
    return `${n} ${currency}`;
  }
};

export const fmtTime = (iso: string | null | undefined, lang: "vi" | "en" = "vi"): string => {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString(lang === "en" ? "en-US" : "vi-VN", { hour12: false, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
};

export type PlatformKey = "facebook" | "instagram" | "zalo" | "threads" | "tiktok_shop";

export const CHANNELS: Record<PlatformKey, { label: string; icon: string }> = {
  facebook: { label: "Facebook", icon: "📘" },
  instagram: { label: "Instagram", icon: "📸" },
  zalo: { label: "Zalo OA", icon: "💬" },
  threads: { label: "Threads", icon: "🧵" },
  tiktok_shop: { label: "TikTok Shop", icon: "🎵" },
};

export const channelLabel = (p: string | null | undefined): string => (p && CHANNELS[p as PlatformKey]?.label) || p || "—";

export type ChannelCapabilities = {
  inbound_messages: boolean;
  reply_messages: boolean;
  inbound_comments: boolean;
  reply_comments: boolean;
  private_reply: boolean;
  publish_post: boolean;
  publish_kinds: string[];
  schedule_post: boolean;
  poll_replies: boolean;
  insights: boolean;
  message_window_hours: number | null;
  human_agent_window_hours: number | null;
  max_text_chars: number | null;
  paid_addons: string[];
};

export type ChannelAccount = {
  id: number;
  external_id: string;
  name: string;
  status: string;
  username?: string;
  token_expires_at?: string | null;
  last_error?: string;
  zns?: { enabled: boolean; template_id: string } | null;
};

export type ChannelInfo = {
  key: PlatformKey;
  title: string;
  description: string;
  capabilities: ChannelCapabilities;
  unsupported: { capability: string; reason: string }[];
  permissions: string[];
  webhook_url: string;
  connect_mode: "page" | "link_instagram" | "oauth";
  connect_steps: string[];
  review_requirements: string[];
  env_vars: { name: string; purpose: string; required_live: boolean; secret: boolean }[];
  status: "not_connected" | "connected" | "needs_reauth";
  accounts: ChannelAccount[];
  live_ready: boolean;
  missing_env: string[];
  mode: "mock" | "live";
};

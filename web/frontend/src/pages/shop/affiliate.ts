/** Types and small rules for the affiliate section (/v1/shop/shops/{id}/affiliate). */

export type AfChannel = "facebook" | "threads" | "tiktok";
export type AfStatus = "draft" | "approving" | "scheduled" | "waiting" | "published" | "failed";

export type AfPost = {
  id: number;
  channel: AfChannel;
  code: string;
  body: string;
  generation: "template" | "model";
  tracking_url: string;
  link_error: string;
  status: AfStatus;
  error: string;
  scheduled_at: string | null;
  published_at: string | null;
};

export type AfItem = {
  id: number;
  url: string;
  marketplace: string;
  name: string;
  price: number | null;
  commission_rate: number | null;
  commission_per_order: number | null;
  notes: string;
  posts: AfPost[];
};

export type AfListedPost = AfPost & { item_id: number; title: string };

export type AfRow = {
  post_id: number | null;
  title: string | null;
  channel: AfChannel | null;
  marketplace: string | null;
  orders: number;
  waiting: number;
  approved: number;
  rejected: number;
};

export type AfTotal = { orders: number; waiting: number; approved: number; rejected: number; commission: number };

export type AfToday = {
  review: { item_id: number; title: string; channels: AfChannel[] }[];
  failed: AfListedPost[];
  upcoming: AfListedPost[];
  month: string;
  total: AfTotal;
  best: AfRow | null;
};

export type AfConnections = {
  accesstrade: {
    connected: boolean;
    key_last4: string;
    campaigns: { id: string; name: string; merchant: string }[];
    last_sync_at: string | null;
    last_error: string;
  };
  shopee_report: { last_import_at: string | null };
  facebook_page: string | null;
};

export const CHANNEL_NAME: Record<AfChannel, string> = { facebook: "Facebook", threads: "Threads", tiktok: "TikTok" };

export const MARKET_NAME: Record<string, string> = { shopee: "Shopee", tiktok_shop: "TikTok Shop", lazada: "Lazada" };

/** The next 19:30 that Facebook still accepts, as a `datetime-local` value. */
export function defaultSlot(now: Date): string {
  const at = new Date(now);
  at.setHours(19, 30, 0, 0);
  if (at.getTime() - now.getTime() < 15 * 60_000) at.setDate(at.getDate() + 1);
  const two = (n: number) => String(n).padStart(2, "0");
  return `${at.getFullYear()}-${two(at.getMonth() + 1)}-${two(at.getDate())}T${two(at.getHours())}:${two(at.getMinutes())}`;
}

/** The current month and the ones before it, newest first, as `YYYY-MM`. */
export function recentMonths(current: string, count = 6): string[] {
  const [year, month] = current.split("-").map(Number);
  return Array.from({ length: count }, (_, back) => {
    const index = year * 12 + (month - 1) - back;
    return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
  });
}

export const canApprove = (post: AfPost): boolean => (post.status === "draft" || post.status === "failed") && post.tracking_url !== "";

export const isDue = (post: AfPost, now: Date): boolean =>
  post.status === "waiting" && (post.scheduled_at === null || new Date(post.scheduled_at) <= now);

/** What the user pastes when posting by hand. TikTok captions have no clickable link, so it stays separate. */
export const copyText = (post: AfPost): string =>
  post.channel === "tiktok" || post.body.includes(post.tracking_url) ? post.body : `${post.body}\n\n${post.tracking_url}`;

/** "Facebook" when the product has one post there, "Facebook 2" for the second one. */
export const postLabel = (posts: AfPost[], post: AfPost): string => {
  const same = posts.filter((p) => p.channel === post.channel);
  return same.length > 1 ? `${CHANNEL_NAME[post.channel]} ${same.findIndex((p) => p.id === post.id) + 1}` : CHANNEL_NAME[post.channel];
};

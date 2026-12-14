import { getKey, ShopApiError } from "../shopApi";

const API_BASE = import.meta.env.VITE_API_URL || "";

/** Like `api()` but keeps the whole JSON error body (address resolution candidates, provider list, ...). */
export class ShipApiError extends ShopApiError {
  body: Record<string, any>;
  constructor(status: number, message: string, code: string | undefined, body: Record<string, any>) {
    super(status, message, code);
    this.body = body;
  }
}

export async function sapi<T = any>(path: string, init: RequestInit & { json?: unknown } = {}): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${getKey()}` };
  let body = init.body;
  if (init.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(init.json);
  }
  const res = await fetch(`${API_BASE}/v1/shop${path}`, { ...init, headers: { ...headers, ...(init.headers as object) }, body });
  if (!res.ok) {
    let j: Record<string, any> = {};
    try {
      j = await res.json();
    } catch {
      /* non-JSON error */
    }
    const detail = typeof j.detail === "string" ? j.detail : res.statusText;
    throw new ShipApiError(res.status, detail, j.code, j);
  }
  return res.json() as Promise<T>;
}

export type ProviderInfo = {
  key: string;
  title: string;
  implemented: boolean;
  supports_master_data: boolean;
  credential_fields: { name: string; label: string; secret: boolean; required?: boolean }[];
  access_requirements: string;
  docs_url: string;
};

export type ShipSettings = {
  pickup: Record<string, string>;
  default_item_weight_g: number;
  dimensions: { length: number; width: number; height: number };
  payer: "shop" | "buyer";
  required_note: string;
  transport: "road" | "fly";
  insure: boolean;
  auto_notify: boolean;
};

export type Connection = {
  id: number;
  provider: string;
  title: string;
  status: string;
  token_last4: string;
  shop_ref: string;
  sandbox: boolean;
  settings: ShipSettings;
  last_error: string;
  last_checked_at: string | null;
  webhook_url: string;
};

export type Notify = { state: "" | "draft" | "sent"; draft: string; can_send: boolean; blocked_reason: string; sent_at: string | null };

export type Shipment = {
  id: number;
  order_id: number;
  provider: string;
  title: string;
  client_code: string;
  tracking_code: string;
  status: string;
  status_label: string;
  reason: string;
  fee: number;
  cod_amount: number;
  payer: string;
  expected_delivery: string;
  error: string;
  active: boolean;
  cancellable: boolean;
  created_at: string | null;
  status_time: string | null;
  last_polled_at: string | null;
  notify: Notify;
  events: { status: string; label: string; reason: string; source: string; time: string | null }[];
};

export type Unit = { id: number | null; name: string };

export type Resolution = {
  status: "resolved" | "ambiguous" | "unresolved";
  province: Unit | null;
  ward: Unit | null;
  street: string;
  legacy_district: string;
  missing: string[];
  candidates: { provinces: Unit[]; wards: Unit[] };
  master_data: boolean;
};

export type Quote = {
  provider: string;
  title: string;
  total_fee?: number;
  insurance_fee?: number;
  deliverable?: boolean;
  cod_amount?: number;
  error?: string;
  code?: string;
};

export const SHIPMENT_TONE: Record<string, "info" | "warn" | "ok" | "bad" | "muted"> = {
  created: "info",
  picking: "info",
  picked: "warn",
  in_transit: "warn",
  delivering: "warn",
  delivered: "ok",
  delivery_failed: "bad",
  pickup_failed: "bad",
  returning: "bad",
  returned: "bad",
  canceled: "muted",
  exception: "bad",
  failed: "bad",
};

export const NOTIFY_BLOCK: Record<string, string> = {
  outside_24h_window: "Đã quá 24 giờ kể từ tin nhắn cuối của khách — Messenger không cho gửi chủ động.",
  no_conversation: "Đơn không gắn với hội thoại Messenger.",
  not_messenger: "Đơn không đến từ Messenger (không thể gửi tin).",
  no_page_token: "Page chưa có token để gửi tin.",
};

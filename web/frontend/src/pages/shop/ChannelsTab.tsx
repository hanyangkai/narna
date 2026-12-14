import { useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Capability = { status: string; enabled: boolean; reason: string; doc_url: string };
type Account = {
  id: number;
  name: string;
  external_shop_id: string;
  status: string;
  authorized_until: string | null;
  last_order_sync_at: string | null;
  last_product_sync_at: string | null;
  last_error: string;
  warnings: string[];
};
type Marketplace = {
  channel: string;
  name: string;
  configured: boolean;
  missing_config: string[];
  capabilities: Record<string, Capability>;
  accounts: Account[];
};
type Review = { id: number; rating: number; buyer: string; text: string; status: string; draft_text: string; draft_note: string };
type ChatSession = { id: number; title: string; unread: number; needs_human: boolean; draft_text: string };

const CAP_LABEL: Record<string, string> = {
  orders: "Đơn hàng",
  products: "Sản phẩm",
  reviews: "Trả lời đánh giá",
  chat: "Chat người mua",
  video: "Video",
  webhooks: "Push realtime",
};
const CAP_TONE: Record<string, "ok" | "warn" | "bad" | "muted"> = { available: "ok", flagged: "warn", not_possible: "bad", deferred: "muted", unverified: "muted" };
const CAP_TEXT: Record<string, string> = { available: "Có", flagged: "Tắt (cờ tính năng)", not_possible: "Không thể", deferred: "Chưa làm", unverified: "Chưa xác minh" };
const WARN_TEXT: Record<string, string> = {
  reauth_required: "Cần uỷ quyền lại",
  revoked: "Đã ngắt kết nối",
  authorization_expiring: "Uỷ quyền sắp hết hạn",
};

function summarize(res: unknown): string {
  if (!res || typeof res !== "object") return "xong";
  const parts = Object.entries(res as Record<string, unknown>)
    .filter(([k, v]) => k !== "account" && v && typeof v === "object")
    .flatMap(([, v]) => Object.entries(v as Record<string, unknown>).map(([k, n]) => `${k}: ${String(n)}`));
  return parts.length ? parts.join(" · ") : "xong";
}

function fmt(d: string | null): string {
  return d ? new Date(d).toLocaleString("vi-VN") : "—";
}

function Reviews({ shop, channel, account }: { shop: ShopSummary; channel: string; account: Account }) {
  const base = `/shops/${shop.id}/marketplaces/${channel}/accounts/${account.id}`;
  const list = useAsync(() => api<{ reviews: Review[] }>(`${base}/reviews`), [base]);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const run = async (label: string, fn: () => Promise<unknown>) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ kind: "ok", text: label });
      list.reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    }
  };
  return (
    <div>
      <h4>Đánh giá sản phẩm — AI soạn nháp, bạn duyệt mới gửi</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <button type="button" className="btn btn-secondary" onClick={() => run("Đã đồng bộ đánh giá", () => api(`${base}/sync/reviews`, { method: "POST" }))}>
        Đồng bộ đánh giá
      </button>
      <ul className="shop-list">
        {(list.data?.reviews ?? []).map((r) => {
          const text = edits[r.id] ?? r.draft_text;
          const done = r.status === "sent" || r.status === "replied_elsewhere";
          return (
            <li key={r.id} style={{ display: "block" }}>
              <div>
                {"★".repeat(r.rating)} <b>{r.buyer}</b> <Badge tone={done ? "ok" : "muted"}>{r.status}</Badge>
              </div>
              <p>{r.text || <i>(chỉ chấm sao)</i>}</p>
              {!done && (
                <>
                  <textarea rows={3} value={text} placeholder="Bấm «Soạn nháp» để AI gợi ý, hoặc tự viết" onChange={(e) => setEdits({ ...edits, [r.id]: e.target.value })} />
                  <div className="shop-post-actions">
                    <button type="button" className="btn btn-secondary" onClick={() => run("Đã soạn nháp", () => api(`${base}/reviews/${r.id}/draft`, { method: "POST" }))}>
                      Soạn nháp
                    </button>
                    <button type="button" className="btn btn-primary" disabled={!text.trim()} onClick={() => run("Đã gửi trả lời", () => api(`${base}/reviews/${r.id}/approve`, { method: "POST", json: { text } }))}>
                      Duyệt &amp; gửi
                    </button>
                    <button type="button" className="btn btn-secondary" onClick={() => run("Đã bỏ qua", () => api(`${base}/reviews/${r.id}/skip`, { method: "POST" }))}>
                      Bỏ qua
                    </button>
                  </div>
                </>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function Chat({ shop, channel, account }: { shop: ShopSummary; channel: string; account: Account }) {
  const base = `/shops/${shop.id}/marketplaces/${channel}/accounts/${account.id}`;
  const list = useAsync(() => api<{ sessions: ChatSession[] }>(`${base}/chat/sessions`), [base]);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const run = async (label: string, fn: () => Promise<unknown>) => {
    setMsg(null);
    try {
      await fn();
      setMsg({ kind: "ok", text: label });
      list.reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    }
  };
  return (
    <div>
      <h4>Chat Lazada — NaNa chỉ soạn nháp, bạn bấm gửi</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      <button type="button" className="btn btn-secondary" onClick={() => run("Đã đồng bộ lịch sử chat", () => api(`${base}/chat/sync`, { method: "POST" }))}>
        Đồng bộ lịch sử chat
      </button>
      <ul className="shop-list">
        {(list.data?.sessions ?? []).map((s) => {
          const text = edits[s.id] ?? s.draft_text;
          return (
            <li key={s.id} style={{ display: "block" }}>
              <b>{s.title || `Khách #${s.id}`}</b> {s.unread > 0 && <Badge tone="warn">{s.unread} chưa đọc</Badge>} {s.needs_human && <Badge tone="bad">Cần người trả lời</Badge>}
              <textarea rows={2} value={text} placeholder="Nháp trả lời" onChange={(e) => setEdits({ ...edits, [s.id]: e.target.value })} />
              <div className="shop-post-actions">
                <button type="button" className="btn btn-secondary" onClick={() => run("Đã soạn nháp", () => api(`${base}/chat/sessions/${s.id}/draft`, { method: "POST" }))}>
                  Soạn nháp
                </button>
                <button type="button" className="btn btn-primary" disabled={!text.trim()} onClick={() => run("Đã gửi", () => api(`${base}/chat/sessions/${s.id}/send`, { method: "POST", json: { text } }))}>
                  Gửi
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function MarketCard({ shop, m, reload }: { shop: ShopSummary; m: Marketplace; reload: () => void }) {
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await fn();
      setMsg({ kind: "ok", text: `${label}: ${summarize(res)}` });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };
  const connect = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api<{ authorize_url: string }>(`/shops/${shop.id}/marketplaces/${m.channel}/authorize`, { method: "POST" });
      window.location.href = r.authorize_url;
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
      setBusy(false);
    }
  };
  const chat = m.capabilities.chat;
  return (
    <Card title={m.name} actions={m.configured ? <Badge tone="ok">Sẵn sàng</Badge> : <Badge tone="warn">Chưa cấu hình máy chủ</Badge>}>
      {!m.configured && <Notice kind="info">Máy chủ thiếu cấu hình: {m.missing_config.join(", ")}</Notice>}
      {m.channel === "shopee" && chat && (
        <Notice kind="info">
          Shopee không có chat người mua trong NaNa: {chat.reason}
        </Notice>
      )}
      <p>
        {Object.entries(m.capabilities).map(([k, c]) => (
          <span key={k} title={c.reason} style={{ marginRight: 8 }}>
            <Badge tone={CAP_TONE[c.status] ?? "muted"}>
              {CAP_LABEL[k] ?? k}: {CAP_TEXT[c.status] ?? c.status}
            </Badge>
          </span>
        ))}
      </p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy || !m.configured} onClick={connect}>
          {m.accounts.length ? "Kết nối thêm / uỷ quyền lại" : `Kết nối ${m.name}`}
        </button>
      </div>
      {m.accounts.map((a) => {
        const base = `/shops/${shop.id}/marketplaces/${m.channel}/accounts/${a.id}`;
        return (
          <div key={a.id} className="shop-card" style={{ marginTop: 12 }}>
            <b>{a.name || a.external_shop_id}</b> <Badge tone={a.status === "connected" ? "ok" : "bad"}>{a.status}</Badge>{" "}
            {a.warnings.map((w) => (
              <Badge key={w} tone="warn">{WARN_TEXT[w] ?? w}</Badge>
            ))}
            <p>
              Uỷ quyền đến: {fmt(a.authorized_until)} · Đồng bộ đơn: {fmt(a.last_order_sync_at)} · Đồng bộ sản phẩm: {fmt(a.last_product_sync_at)}
            </p>
            {a.last_error && <Notice kind="error">{a.last_error}</Notice>}
            <div className="shop-post-actions">
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act("Đơn hàng", () => api(`${base}/sync/orders`, { method: "POST", json: { days: 15 } }))}>
                Đồng bộ đơn hàng
              </button>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act("Sản phẩm", () => api(`${base}/sync/products`, { method: "POST", json: {} }))}>
                Đồng bộ sản phẩm vào Kiến thức Shop
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={() => window.confirm("Ngắt kết nối sẽ xoá token đã lưu. Tiếp tục?") && act("Ngắt kết nối", () => api(base, { method: "DELETE" }))}
              >
                Ngắt kết nối
              </button>
            </div>
            {m.capabilities.reviews?.enabled && a.status === "connected" && <Reviews shop={shop} channel={m.channel} account={a} />}
            {chat?.enabled && a.status === "connected" && <Chat shop={shop} channel={m.channel} account={a} />}
          </div>
        );
      })}
    </Card>
  );
}

export default function ChannelsTab({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<{ mode: string; marketplaces: Marketplace[] }>(`/shops/${shop.id}/marketplaces`), [shop.id]);
  const params = new URLSearchParams(window.location.search);
  const status = params.get("status");
  return (
    <div className="shop-stack">
      <Card title="Kênh bán hàng: Shopee &amp; Lazada">
        <p>
          Đồng bộ đơn hàng và sản phẩm từ sàn vào NaNa. Chế độ máy chủ: <Badge tone={data.data?.mode === "live" ? "warn" : "info"}>{data.data?.mode ?? "…"}</Badge>
        </p>
        {status === "connected" && <Notice kind="ok">Đã kết nối {params.get("marketplace")}.</Notice>}
        {status === "error" && <Notice kind="error">Kết nối thất bại ({params.get("code")}). Thử lại từ nút «Kết nối».</Notice>}
        {data.error && <Notice kind="error">{data.error}</Notice>}
      </Card>
      {(data.data?.marketplaces ?? []).map((m) => (
        <MarketCard key={m.channel} shop={shop} m={m} reload={data.reload} />
      ))}
    </div>
  );
}

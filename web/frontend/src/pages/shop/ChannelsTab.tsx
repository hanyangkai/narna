import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, API_BASE, CHANNELS, fmtTime, type ChannelAccount, type ChannelCapabilities, type ChannelInfo, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync } from "./ui";

const STATUS: Record<ChannelInfo["status"], { label: string; tone: "ok" | "warn" | "muted" }> = {
  connected: { label: "Đã kết nối", tone: "ok" },
  needs_reauth: { label: "Cần kết nối lại", tone: "warn" },
  not_connected: { label: "Chưa kết nối", tone: "muted" },
};

const CAPS: [keyof ChannelCapabilities, string][] = [
  ["inbound_messages", "Nhận tin nhắn"],
  ["reply_messages", "Trả lời tin nhắn"],
  ["inbound_comments", "Đọc bình luận"],
  ["reply_comments", "Trả lời bình luận"],
  ["private_reply", "Trả lời riêng bình luận"],
  ["publish_post", "Đăng bài"],
  ["schedule_post", "Hẹn giờ đăng"],
  ["insights", "Thống kê"],
];

function Capabilities({ caps }: { caps: ChannelCapabilities }) {
  return (
    <>
      <ul className="shop-caps" aria-label="Tính năng">
        {CAPS.map(([k, label]) => (
          <li key={k} className={caps[k] ? "shop-cap-on" : "shop-cap-off"}>
            <span aria-hidden>{caps[k] ? "✓" : "—"}</span> {label}
            <span className="shop-sr"> {caps[k] ? "có" : "không hỗ trợ"}</span>
          </li>
        ))}
      </ul>
      <p className="shop-muted">
        {caps.message_window_hours ? `Trả lời tự do trong ${caps.message_window_hours} giờ sau tin nhắn cuối của khách. ` : ""}
        {caps.human_agent_window_hours && caps.message_window_hours && caps.human_agent_window_hours > caps.message_window_hours
          ? `Chủ shop có thể trả lời đến ${Math.round(caps.human_agent_window_hours / 24)} ngày nếu được duyệt tính năng Human Agent. `
          : ""}
        {caps.publish_kinds.length ? `Loại bài: ${caps.publish_kinds.map((k) => (k === "reel" ? "Reels" : "bài viết")).join(", ")}.` : ""}
      </p>
    </>
  );
}

function CopyField({ label, value }: { label: string; value: string }) {
  const [done, setDone] = useState(false);
  return (
    <Field label={label}>
      <div className="shop-copy">
        <input readOnly value={value} onFocus={(e) => e.currentTarget.select()} />
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => navigator.clipboard?.writeText(value).then(() => setDone(true), () => undefined)}
        >
          {done ? "Đã chép" : "Chép"}
        </button>
      </div>
    </Field>
  );
}

function ZnsPanel({ shop, account, reload }: { shop: ShopSummary; account: ChannelAccount; reload: () => void }) {
  const [tpl, setTpl] = useState(account.zns?.template_id ?? "");
  const [on, setOn] = useState(account.zns?.enabled ?? false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const save = async () => {
    setMsg(null);
    try {
      await api(`/shops/${shop.id}/channels/zalo/zns`, { method: "PUT", json: { enabled: on, template_id: tpl.trim() } });
      setMsg({ kind: "ok", text: on ? "Đã bật thông báo đơn qua ZNS" : "Đã lưu (ZNS đang tắt)" });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    }
  };
  return (
    <details className="shop-details">
      <summary>Thông báo đơn hàng qua ZNS <Badge tone="warn">Trả phí</Badge></summary>
      <p className="shop-muted">
        Zalo Notification Service gửi tin thông báo đơn tới số điện thoại khách bằng mẫu đã được Zalo duyệt. Mỗi tin ZNS do Zalo tính phí. Mặc định chạy chế độ thử (chỉ gửi tới quản trị viên) cho đến khi
        quản trị hệ thống chuyển sang production. Cần gói Pro trở lên.
      </p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <Field label="Template ID (do Zalo cấp)">
        <input value={tpl} onChange={(e) => setTpl(e.target.value)} placeholder="vd. 7895417a7d3f9461cd2e" />
      </Field>
      <label className="shop-check">
        <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} /> Gửi ZNS khi có đơn mới
      </label>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" onClick={save}>
          Lưu ZNS
        </button>
      </div>
    </details>
  );
}

function ChannelCard({ shop, ch, goto, reload }: { shop: ShopSummary; ch: ChannelInfo; goto: (t: string) => void; reload: () => void }) {
  const meta = CHANNELS[ch.key];
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error" | "info"; text: string } | null>(null);
  const [igId, setIgId] = useState("");
  const [sim, setSim] = useState("Tã quần size XXL giá bao nhiêu shop?");
  const [insights, setInsights] = useState<Record<string, number> | null>(null);
  const st = STATUS[ch.status];
  const connected = ch.status !== "not_connected";
  const base = `/shops/${shop.id}/channels`;

  const run = async (fn: () => Promise<string | void>) => {
    setBusy(true);
    setMsg(null);
    try {
      const text = await fn();
      if (text) setMsg({ kind: "ok", text });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const connectOAuth = () =>
    run(async () => {
      const out = await api<{ authorize_url: string; state: string }>(`${base}/${ch.key}/oauth/connect-url`, { method: "POST" });
      if (ch.mode === "mock") {
        // Mock mode has no real Zalo/Threads login: complete the handshake against our own callback.
        const q = new URLSearchParams({ code: `mock-${shop.id}`, state: out.state, ...(ch.key === "zalo" ? { oa_id: `mock-oa-${shop.id}` } : {}) });
        await fetch(`${API_BASE}/v1/shop/channels/${ch.key}/oauth/callback?${q}`, { redirect: "manual" });
        return "Đã kết nối (chế độ thử nghiệm)";
      }
      window.location.href = out.authorize_url;
    });

  const connectInstagram = () =>
    run(async () => {
      await api(`${base}/instagram/connect`, { method: "POST", json: igId.trim() ? { ig_user_id: igId.trim() } : {} });
      return "Đã kết nối Instagram";
    });

  return (
    <Card
      title={
        <span>
          <span aria-hidden>{meta.icon}</span> {ch.title} <Badge tone={st.tone}>{st.label}</Badge>
        </span>
      }
      className="shop-channel"
    >
      <p>{ch.description}</p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {ch.mode === "live" && !ch.live_ready && (
        <Notice kind="error">Máy chủ còn thiếu cấu hình: {ch.missing_env.join(", ")}</Notice>
      )}

      {connected && (
        <ul className="shop-list">
          {ch.accounts.map((a) => (
            <li key={a.id}>
              <span>
                <strong>{a.name || a.external_id}</strong>
                <div className="shop-muted">
                  ID {a.external_id}
                  {a.token_expires_at ? ` · token hết hạn ${fmtTime(a.token_expires_at)}` : ""}
                </div>
                {a.last_error && <div className="shop-err-text">{a.last_error}</div>}
              </span>
              <Badge tone={a.status === "connected" ? "ok" : "warn"}>{a.status === "connected" ? "Hoạt động" : "Cần kết nối lại"}</Badge>
            </li>
          ))}
        </ul>
      )}

      <Capabilities caps={ch.capabilities} />

      {ch.unsupported.length > 0 && (
        <details className="shop-details">
          <summary>Giới hạn của nền tảng ({ch.unsupported.length})</summary>
          <ul className="shop-ticks">
            {ch.unsupported.map((u) => (
              <li key={u.capability}>{u.reason}</li>
            ))}
          </ul>
        </details>
      )}

      <details className="shop-details" open={!connected}>
        <summary>Hướng dẫn kết nối</summary>
        <ol className="shop-ticks">
          {ch.connect_steps.map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ol>
        <CopyField label="Webhook URL" value={ch.webhook_url} />
        <p className="shop-muted">Quyền cần có: {ch.permissions.join(", ")}</p>
        {ch.review_requirements.length > 0 && (
          <>
            <p className="shop-muted">
              <strong>Duyệt ứng dụng:</strong>
            </p>
            <ul className="shop-ticks">
              {ch.review_requirements.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </>
        )}
      </details>

      <div className="shop-post-actions">
        {ch.key === "facebook" && (
          <button type="button" className="btn btn-primary" onClick={() => goto("content")}>
            {connected ? "Quản lý Page" : "Kết nối Page"}
          </button>
        )}
        {ch.key === "instagram" && (
          <>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={connectInstagram}>
              {connected ? "Kết nối lại" : "Kết nối Instagram"}
            </button>
            <input className="shop-inline-input" value={igId} onChange={(e) => setIgId(e.target.value)} placeholder="Instagram ID (nếu không tự tìm thấy)" aria-label="Instagram ID" />
          </>
        )}
        {(ch.key === "zalo" || ch.key === "threads") && (
          <button type="button" className="btn btn-primary" disabled={busy} onClick={connectOAuth}>
            {connected ? "Kết nối lại" : ch.key === "zalo" ? "Kết nối Zalo OA" : "Kết nối Threads"}
          </button>
        )}
        {connected && ch.key !== "facebook" && (
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(async () => { await api(`${base}/${ch.key}`, { method: "DELETE" }); return "Đã ngắt kết nối"; })}>
            Ngắt kết nối
          </button>
        )}
        {connected && ch.key === "threads" && (
          <>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(async () => {
              const out = await api<{ results: { status: string }[] }>(`${base}/threads/sync`, { method: "POST" });
              return `Đã đồng bộ ${out.results.length} bình luận`;
            })}>
              Đồng bộ bình luận
            </button>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(async () => {
              setInsights((await api<{ insights: Record<string, number> }>(`${base}/threads/insights`)).insights);
            })}>
              Xem thống kê
            </button>
          </>
        )}
      </div>

      {insights && (
        <div className="shop-kpis" aria-label="Thống kê Threads">
          {Object.entries(insights).map(([k, v]) => (
            <div key={k}>
              <span>{INSIGHT_LABEL[k] ?? k}</span>
              <strong>{v.toLocaleString("vi-VN")}</strong>
            </div>
          ))}
        </div>
      )}

      {ch.key === "zalo" && connected && ch.accounts[0] && <ZnsPanel shop={shop} account={ch.accounts[0]} reload={reload} />}

      {ch.mode === "mock" && connected && (
        <details className="shop-details">
          <summary>Mô phỏng khách nhắn tới (chế độ thử nghiệm)</summary>
          <div className="shop-chat-input">
            <input value={sim} onChange={(e) => setSim(e.target.value)} aria-label={`Tin nhắn thử ${ch.title}`} />
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy || !sim.trim()}
              onClick={() => run(async () => {
                const out = await api<{ results: { status: string }[] }>(`${base}/${ch.key}/simulate`, { method: "POST", json: { kind: ch.key === "threads" ? "comment" : "message", text: sim } });
                return `Kết quả: ${out.results.map((r) => r.status).join(", ")} — xem ở Hộp thư / Bình luận`;
              })}
            >
              Gửi thử
            </button>
          </div>
        </details>
      )}
    </Card>
  );
}

const INSIGHT_LABEL: Record<string, string> = {
  views: "Lượt xem",
  likes: "Lượt thích",
  replies: "Bình luận",
  reposts: "Đăng lại",
  quotes: "Trích dẫn",
  followers_count: "Người theo dõi",
};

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

function SocialChannels({ shop, goto }: { shop: ShopSummary; goto: (t: string) => void }) {
  const [params] = useSearchParams();
  const data = useAsync(() => api<{ mode: "mock" | "live"; channels: ChannelInfo[] }>(`/shops/${shop.id}/channels`), [shop.id]);
  const [flash, setFlash] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    const oauth = params.get("oauth");
    if (!oauth) return;
    const name = CHANNELS[params.get("channel") as keyof typeof CHANNELS]?.label ?? "Kênh";
    setFlash(oauth === "ok" ? { kind: "ok", text: `Đã kết nối ${name}` } : { kind: "error", text: `Không kết nối được ${name}: ${params.get("message") ?? "lỗi không xác định"}` });
  }, [params]);

  const connected = data.data?.channels.filter((c) => c.status !== "not_connected").length ?? 0;
  return (
    <div className="shop-stack">
      <Notice kind="info">
        Một hộp thư, một danh sách đơn và một kho kiến thức cho mọi kênh: Nana trả lời khách trên Facebook, Instagram, Zalo OA và Threads bằng cùng thông tin shop, cùng hạn mức tin nhắn AI
        {data.data ? ` (đang kết nối ${connected}/${data.data.channels.length} kênh)` : ""}.
      </Notice>
      {flash && <Notice kind={flash.kind} onClose={() => setFlash(null)}>{flash.text}</Notice>}
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <div className="shop-grid shop-grid-2">
        {data.data?.channels.map((c) => (
          <ChannelCard key={c.key} shop={shop} ch={c} goto={goto} reload={data.reload} />
        ))}
      </div>
      {!data.data && !data.error && <p className="shop-muted">Đang tải…</p>}
    </div>
  );
}

function Marketplaces({ shop }: { shop: ShopSummary }) {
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

type TikTokConnection = {
  id: number;
  tiktok_shop_id: string;
  shop_name: string;
  region: string;
  status: string;
  customer_service_enabled: boolean;
  last_order_sync_at_iso: string | null;
  last_product_sync_at_iso: string | null;
  authorization_expires_at_iso: string | null;
  last_error: string;
  webhook?: {
    address: string;
    recent_count: number;
    last_event_type: string | null;
    last_event_status: string | null;
    last_event_at: string | null;
    last_error: string | null;
  };
};

type TikTokStatus = {
  mode: string;
  configured: boolean;
  missing_config: string[];
  connections: TikTokConnection[];
};

function TikTokShopCard({ shop }: { shop: ShopSummary }) {
  const caps = useAsync(
    () => api<{ configured: boolean; mode: string; missing_config?: string[] }>("/tiktok-shop/capabilities"),
    [shop.id],
  );
  const status = useAsync(() => api<TikTokStatus>(`/tiktok-shop/shops/${shop.id}/status`), [shop.id]);
  const [params] = useSearchParams();
  const [flash, setFlash] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    const tiktok = params.get("tiktok");
    if (!tiktok) return;
    if (tiktok === "connected") {
      setFlash({ kind: "ok", text: "Đã kết nối TikTok Shop. Đồng bộ đơn/sản phẩm hoặc mở Hộp thư để xem tin nhắn." });
      status.reload();
    } else {
      setFlash({ kind: "error", text: `Kết nối TikTok Shop thất bại (${params.get("reason") || "lỗi"}). Thử lại từ nút «Kết nối».` });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const configured = caps.data?.configured ?? status.data?.configured ?? false;
  const missing = caps.data?.missing_config ?? status.data?.missing_config ?? [];
  const connections = status.data?.connections ?? [];
  const active = connections.find((c) => c.status === "connected") ?? connections[0];

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await fn();
      setMsg({ kind: "ok", text: `${label}: ${summarize(res)}` });
      status.reload();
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
      const r = await api<{ authorize_url: string; mode: string }>(`/tiktok-shop/shops/${shop.id}/authorize`, { method: "POST" });
      const url = r.authorize_url.startsWith("http") ? r.authorize_url : `${API_BASE}${r.authorize_url}`;
      // One-click OAuth: browser follows TikTok (live) or our mock callback — no manual code copy.
      window.location.href = url;
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
      setBusy(false);
    }
  };

  const syncNow = () =>
    act("Đồng bộ ngay", async () => {
      const orders = await api(`/tiktok-shop/shops/${shop.id}/sync/orders`, { method: "POST" });
      const products = await api(`/tiktok-shop/shops/${shop.id}/sync/products`, { method: "POST" });
      return { orders, products };
    });

  return (
    <div className="shop-stack">
      <Card
        title={
          <span>
            <span aria-hidden>🎵</span> TikTok Shop{" "}
            {active?.status === "connected" ? (
              <Badge tone="ok">Đã kết nối</Badge>
            ) : configured ? (
              <Badge tone="muted">Chưa kết nối</Badge>
            ) : (
              <Badge tone="warn">Chưa cấu hình máy chủ</Badge>
            )}
          </span>
        }
      >
        <p>
          Kết nối gian hàng TikTok Shop (VN) bằng OAuth một lần bấm — không cần chép mã. Đồng bộ đơn hàng, sản phẩm và tin nhắn khách vào Nana.
          Chế độ: <Badge tone={status.data?.mode === "live" ? "warn" : "info"}>{status.data?.mode ?? caps.data?.mode ?? "…"}</Badge>
        </p>
        {!configured && missing.length > 0 && (
          <Notice kind="info">Máy chủ thiếu cấu hình: {missing.join(", ")}</Notice>
        )}
        {flash && (
          <Notice kind={flash.kind} onClose={() => setFlash(null)}>
            {flash.text}
          </Notice>
        )}
        {msg && (
          <Notice kind={msg.kind} onClose={() => setMsg(null)}>
            {msg.text}
          </Notice>
        )}
        {status.error && <Notice kind="error">{status.error}</Notice>}
        <div className="shop-post-actions">
          <button type="button" className="btn btn-primary" disabled={busy || !configured} onClick={connect}>
            {active ? "Kết nối lại / uỷ quyền lại" : "Kết nối TikTok Shop"}
          </button>
        </div>
        {active && (
          <div className="shop-card" style={{ marginTop: 12 }}>
            <b>{active.shop_name || active.tiktok_shop_id}</b>{" "}
            <Badge tone={active.status === "connected" ? "ok" : "bad"}>{active.status}</Badge>{" "}
            {active.customer_service_enabled ? <Badge tone="ok">CS chat</Badge> : <Badge tone="muted">CS chờ duyệt</Badge>}
            <p>
              Shop ID: {active.tiktok_shop_id}
              {active.region ? ` · ${active.region}` : ""} · Đồng bộ đơn: {fmt(active.last_order_sync_at_iso)} · Đồng bộ sản phẩm:{" "}
              {fmt(active.last_product_sync_at_iso)}
              {active.authorization_expires_at_iso ? ` · Uỷ quyền đến: ${fmt(active.authorization_expires_at_iso)}` : ""}
            </p>
            {active.webhook && (
              <p className="shop-muted">
                Webhook: {active.webhook.address}
                {active.webhook.last_event_at
                  ? ` · Sự kiện gần nhất: ${active.webhook.last_event_type || "—"} (${active.webhook.last_event_status || "—"}) lúc ${fmt(active.webhook.last_event_at)}`
                  : " · Chưa nhận sự kiện"}
              </p>
            )}
            {active.last_error && <Notice kind="error">{active.last_error}</Notice>}
            <div className="shop-post-actions">
              <button type="button" className="btn btn-primary" disabled={busy || active.status !== "connected"} onClick={syncNow}>
                Đồng bộ ngay
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || active.status !== "connected"}
                onClick={() => act("Đơn hàng", () => api(`/tiktok-shop/shops/${shop.id}/sync/orders`, { method: "POST" }))}
              >
                Đồng bộ đơn hàng
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || active.status !== "connected"}
                onClick={() => act("Sản phẩm", () => api(`/tiktok-shop/shops/${shop.id}/sync/products`, { method: "POST" }))}
              >
                Đồng bộ sản phẩm
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || active.status !== "connected"}
                onClick={() => act("Webhook", () => api(`/tiktok-shop/shops/${shop.id}/webhooks/subscribe`, { method: "POST" }))}
              >
                Đăng ký webhook
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={() =>
                  window.confirm("Ngắt kết nối sẽ xoá token TikTok đã lưu. Tiếp tục?") &&
                  act("Ngắt kết nối", () => api(`/tiktok-shop/shops/${shop.id}/connection`, { method: "DELETE" }))
                }
              >
                Ngắt kết nối
              </button>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}

export default function ChannelsTab({ shop, goto }: { shop: ShopSummary; goto: (t: string) => void }) {
  return (
    <>
      <SocialChannels shop={shop} goto={goto} />
      <TikTokShopCard shop={shop} />
      <Marketplaces shop={shop} />
    </>
  );
}

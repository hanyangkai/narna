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

export default function ChannelsTab({ shop, goto }: { shop: ShopSummary; goto: (t: string) => void }) {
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

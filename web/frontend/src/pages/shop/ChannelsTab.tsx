import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, API_BASE, CHANNELS, fmtTime, notifySocialChannels, type ChannelAccount, type ChannelCapabilities, type ChannelInfo, type ShopSummary } from "./shopApi";
import { pagesToTick, type PickPage } from "./facebookPages";
import { fbOAuthErrorMessage } from "./fbOAuthMessages";
import { tiktokOAuthErrorMessage } from "./tiktokOAuthMessages";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";

const STATUS: Record<ChannelInfo["status"], { label: string; en: string; tone: "ok" | "warn" | "muted" }> = {
  connected: { label: "Đã kết nối", en: "Connected", tone: "ok" },
  needs_reauth: { label: "Cần kết nối lại", en: "Reconnect", tone: "warn" },
  not_connected: { label: "Chưa kết nối", en: "Not connected", tone: "muted" },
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

const CAPS_EN: Record<string, string> = {
  inbound_messages: "Receive messages",
  reply_messages: "Reply to messages",
  inbound_comments: "Read comments",
  reply_comments: "Reply to comments",
  private_reply: "Private reply to a comment",
  publish_post: "Publish posts",
  schedule_post: "Schedule posts",
  insights: "Insights",
};

function Capabilities({ caps, lang }: { caps: ChannelCapabilities; lang: Lang }) {
  const en = lang === "en";
  return (
    <>
      <ul className="shop-caps" aria-label={en ? "Features" : "Tính năng"}>
        {CAPS.map(([k, label]) => (
          <li key={k} className={caps[k] ? "shop-cap-on" : "shop-cap-off"}>
            <span aria-hidden>{caps[k] ? "✓" : "—"}</span> {en ? CAPS_EN[k] ?? label : label}
            <span className="shop-sr"> {caps[k] ? (en ? "yes" : "có") : en ? "not supported" : "không hỗ trợ"}</span>
          </li>
        ))}
      </ul>
      <p className="shop-muted">
        {caps.message_window_hours ? (en ? `Free replies for ${caps.message_window_hours} hours after the customer’s last message. ` : `Trả lời tự do trong ${caps.message_window_hours} giờ sau tin nhắn cuối của khách. `) : ""}
        {caps.human_agent_window_hours && caps.message_window_hours && caps.human_agent_window_hours > caps.message_window_hours
          ? (en ? `The owner can reply for up to ${Math.round(caps.human_agent_window_hours / 24)} days if Human Agent is approved. ` : `Chủ shop có thể trả lời đến ${Math.round(caps.human_agent_window_hours / 24)} ngày nếu được duyệt tính năng Human Agent. `)
          : ""}
        {caps.publish_kinds.length ? (en ? `Post types: ${caps.publish_kinds.map((k) => (k === "reel" ? "Reels" : k === "video" ? "videos" : "posts")).join(", ")}.` : `Loại bài: ${caps.publish_kinds.map((k) => (k === "reel" ? "Reels" : k === "video" ? "video" : "bài viết")).join(", ")}.`) : ""}
      </p>
    </>
  );
}

function CopyField({ label, value, lang = "en" }: { label: string; value: string; lang?: Lang }) {
  const en = lang === "en";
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
          {done ? (en ? "Copied" : "Đã chép") : en ? "Copy" : "Chép"}
        </button>
      </div>
    </Field>
  );
}

function ZnsPanel({ shop, accounts, reload, lang }: { shop: ShopSummary; accounts: ChannelAccount[]; reload: () => void; lang: Lang }) {
  const en = lang === "en";
  const [picked, setPicked] = useState(() => (accounts.find((a) => a.zns?.enabled) ?? accounts[0]).external_id);
  const account = accounts.find((a) => a.external_id === picked) ?? accounts[0];
  const [tpl, setTpl] = useState(account.zns?.template_id ?? "");
  const [on, setOn] = useState(account.zns?.enabled ?? false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const save = async () => {
    setMsg(null);
    try {
      await api(`/shops/${shop.id}/channels/zalo/zns`, { method: "PUT", json: { enabled: on, template_id: tpl.trim(), account_id: account.external_id } });
      setMsg({ kind: "ok", text: on ? (en ? "Order notices via ZNS are on" : "Đã bật thông báo đơn qua ZNS") : en ? "Saved (ZNS is off)" : "Đã lưu (ZNS đang tắt)" });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    }
  };
  return (
    <details className="shop-details">
      <summary>{en ? "Order notices via ZNS" : "Thông báo đơn hàng qua ZNS"} <Badge tone="warn">{en ? "Paid" : "Trả phí"}</Badge></summary>
      <p className="shop-muted">
        {en
          ? "Zalo Notification Service sends an order notice to the customer’s phone with a template Zalo has approved. Zalo bills each ZNS message. It stays in trial (admin only) until the system admin switches it to production. Opens after your first top-up."
          : "Zalo Notification Service gửi tin thông báo đơn tới số điện thoại khách bằng mẫu đã được Zalo duyệt. Mỗi tin ZNS do Zalo tính phí. Mặc định chạy chế độ thử (chỉ gửi tới quản trị viên) cho đến khi quản trị hệ thống chuyển sang production. Mở sau lần nạp tin nhắn đầu tiên."}
      </p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {accounts.length > 1 && (
        <Field label={en ? "Send from" : "Gửi từ OA"} hint={en ? "Only one OA sends order notices, so the customer is not notified twice." : "Chỉ một OA gửi thông báo đơn, để khách không nhận hai lần."}>
          <select
            value={account.external_id}
            onChange={(e) => {
              const next = accounts.find((a) => a.external_id === e.target.value);
              setPicked(e.target.value);
              setTpl(next?.zns?.template_id ?? "");
              setOn(next?.zns?.enabled ?? false);
            }}
          >
            {accounts.map((a) => <option key={a.id} value={a.external_id}>{a.name || a.external_id}</option>)}
          </select>
        </Field>
      )}
      <Field label={en ? "Template ID (issued by Zalo)" : "Template ID (do Zalo cấp)"}>
        <input value={tpl} onChange={(e) => setTpl(e.target.value)} placeholder="vd. 7895417a7d3f9461cd2e" />
      </Field>
      <label className="shop-check">
        <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} /> {en ? "Send ZNS when a new order arrives" : "Gửi ZNS khi có đơn mới"}
      </label>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" onClick={save}>
          {en ? "Save ZNS" : "Lưu ZNS"}
        </button>
      </div>
    </details>
  );
}

function ChannelCard({ shop, ch, fbPages, goto, reload, lang }: { shop: ShopSummary; ch: ChannelInfo; fbPages: ChannelAccount[]; goto: (t: string) => void; reload: () => void; lang: Lang }) {
  const en = lang === "en";
  const meta = CHANNELS[ch.key];
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error" | "info"; text: string } | null>(null);
  const [igId, setIgId] = useState("");
  const [igPages, setIgPages] = useState<number[]>([]);
  const [sim, setSim] = useState("Tã quần size XXL giá bao nhiêu shop?");
  const [insights, setInsights] = useState<{ account: string; insights: Record<string, number> } | null>(null);
  const st = STATUS[ch.status];
  const connected = ch.status !== "not_connected";
  const serverBlocked = ch.mode === "live" && !ch.live_ready;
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
        const id = ch.accounts.length ? shop.id * 1000 + ch.accounts.length : shop.id;
        const q = new URLSearchParams({ code: `mock-${id}`, state: out.state, ...(ch.key === "zalo" ? { oa_id: `mock-oa-${id}` } : {}) });
        await fetch(`${API_BASE}/v1/shop/channels/${ch.key}/oauth/callback?${q}`, { redirect: "manual" });
        return en ? "Connected (trial mode)" : "Đã kết nối (chế độ thử nghiệm)";
      }
      window.location.href = out.authorize_url;
    });

  const connectInstagram = () =>
    run(async () => {
      const targets = fbPages.length > 1 ? fbPages.filter((p) => igPages.includes(p.id)) : [null];
      const failed: number[] = [];
      const errors: string[] = [];
      for (const page of targets) {
        try {
          // A typed Instagram ID belongs to one Page only.
          await api(`${base}/instagram/connect`, { method: "POST", json: { ...(page ? { page_pk: page.id } : {}), ...(igId.trim() && targets.length === 1 ? { ig_user_id: igId.trim() } : {}) } });
        } catch (e) {
          errors.push(page ? `${page.name || page.external_id}: ${errMsg(e)}` : errMsg(e));
          if (page) failed.push(page.id);
        }
      }
      setIgPages(failed);
      const ok = targets.length - errors.length;
      if (errors.length) {
        if (ok) reload();
        throw new Error(`${ok ? (en ? `Connected ${ok}. ` : `Đã kết nối ${ok} tài khoản. `) : ""}${errors.join(" · ")}`);
      }
      setIgId("");
      return ok > 1 ? (en ? `${ok} Instagram accounts connected` : `Đã kết nối ${ok} tài khoản Instagram`) : en ? "Instagram connected" : "Đã kết nối Instagram";
    });

  const disconnect = (a: ChannelAccount) => {
    const name = a.name || a.external_id;
    if (!window.confirm(en ? `Disconnect ${name}? Nana stops replying there.` : `Ngắt kết nối ${name}? Nana sẽ ngừng trả lời ở đó.`)) return;
    void run(async () => {
      await api(ch.key === "facebook" ? `/shops/${shop.id}/pages/${a.id}` : `${base}/${ch.key}?account_pk=${a.id}`, { method: "DELETE" });
      return en ? `Disconnected ${name}` : `Đã ngắt kết nối ${name}`;
    });
  };

  return (
    <Card
      title={
        <span>
          <span aria-hidden>{meta.icon}</span> {ch.title} <Badge tone={st.tone}>{en ? st.en : st.label}</Badge>
        </span>
      }
      className="shop-channel"
    >
      <p>{en ? CHANNEL_EN[ch.key]?.description ?? ch.description : ch.description}</p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {ch.mode === "live" && !ch.live_ready && (
        <Notice kind="error">{en ? "Server is missing configuration: " : "Máy chủ còn thiếu cấu hình: "}{ch.missing_env.join(", ")}</Notice>
      )}
      {ch.status === "needs_reauth" && (
        <Notice kind="error">
          {en
            ? "A connected Page needs re-authorization. Click Connect with Facebook to refresh the Page token, or Nana cannot reply on that Page."
            : "Có Page cần kết nối lại. Bấm Kết nối bằng Facebook để cấp lại quyền — nếu không Nana không trả lời được trên Page đó."}
        </Notice>
      )}

      {connected && (
        <ul className="shop-list">
          {ch.accounts.map((a) => (
            <li key={a.id}>
              <span>
                <strong>{a.name || a.external_id}</strong>
                <div className="shop-muted">
                  ID {a.external_id}
                  {a.token_expires_at ? ` · ${en ? "token expires" : "token hết hạn"} ${fmtTime(a.token_expires_at, lang)}` : ""}
                </div>
                {a.last_error && <div className="shop-err-text">{a.last_error}</div>}
              </span>
              <span className="shop-post-actions">
                <Badge tone={a.status === "connected" ? "ok" : "warn"}>{a.status === "connected" ? (en ? "Active" : "Hoạt động") : en ? "Reconnect" : "Cần kết nối lại"}</Badge>
                {ch.key === "threads" && (
                  <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(async () => {
                    setInsights(await api<{ account: string; insights: Record<string, number> }>(`${base}/threads/insights?account_id=${encodeURIComponent(a.external_id)}`));
                  })}>
                    {en ? "View insights" : "Xem thống kê"}
                  </button>
                )}
                <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => disconnect(a)}>
                  {en ? "Disconnect" : "Ngắt kết nối"}
                </button>
              </span>
            </li>
          ))}
        </ul>
      )}

      <Capabilities caps={ch.capabilities} lang={lang} />

      {ch.unsupported.length > 0 && (
        <details className="shop-details">
          <summary>{en ? `What ${ch.title} does not let apps do` : `Những việc ${ch.title} chưa cho phần mềm làm`}</summary>
          <ul className="shop-ticks">
            {ch.unsupported.map((u, i) => (
              <li key={u.capability}>{en ? CHANNEL_EN[ch.key]?.limits[i] ?? u.reason : u.reason}</li>
            ))}
          </ul>
        </details>
      )}

      <details className="shop-details" open={!connected}>
        <summary>{en ? "How to connect" : "Hướng dẫn kết nối"}</summary>
        <ol className="shop-ticks">
          {(en ? CHANNEL_EN[ch.key]?.steps ?? ch.connect_steps : ch.connect_steps).map((s, i) => (
            <li key={i}>{s}</li>
          ))}
        </ol>
        <CopyField label="Webhook URL" value={ch.webhook_url} lang={lang} />
        <p className="shop-muted">{en ? "Permissions needed: " : "Quyền cần có: "}{ch.permissions.join(", ")}</p>
        {ch.review_requirements.length > 0 && (
          <>
            <p className="shop-muted">
              <strong>{en ? "App review:" : "Duyệt ứng dụng:"}</strong>
            </p>
            <ul className="shop-ticks">
              {(en ? CHANNEL_EN[ch.key]?.review ?? ch.review_requirements : ch.review_requirements).map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </>
        )}
      </details>

      <div className="shop-post-actions">
        {ch.key === "facebook" && (
          <>
            <FacebookLoginButton shop={shop} connected={connected} disabled={serverBlocked && !connected} lang={lang} />
            <FacebookDeveloperConnect shop={shop} lang={lang} onDone={reload} />
          </>
        )}
        {ch.key === "instagram" && (
          <>
            {fbPages.length > 1 && (
              <fieldset className="shop-page-picks">
                <legend>{en ? "Pages linked to your Instagram accounts" : "Các Page đã liên kết với Instagram"}</legend>
                <label className="shop-check">
                  <input type="checkbox" disabled={busy} checked={igPages.length === fbPages.length} onChange={(e) => setIgPages(e.target.checked ? fbPages.map((p) => p.id) : [])} /> {en ? `Select all (${fbPages.length})` : `Chọn tất cả (${fbPages.length})`}
                </label>
                {fbPages.map((p) => (
                  <label key={p.id} className="shop-check">
                    <input type="checkbox" disabled={busy} checked={igPages.includes(p.id)} onChange={(e) => setIgPages(e.target.checked ? [...igPages, p.id] : igPages.filter((id) => id !== p.id))} /> {p.name || p.external_id}
                  </label>
                ))}
              </fieldset>
            )}
            <button type="button" className="btn btn-primary" disabled={busy || serverBlocked || (fbPages.length > 1 && igPages.length === 0)} onClick={connectInstagram}>
              {connected ? (en ? "Add or reconnect Instagram" : "Thêm hoặc kết nối lại Instagram") : en ? "Connect Instagram" : "Kết nối Instagram"}
            </button>
            <input className="shop-inline-input" value={igId} disabled={igPages.length > 1} onChange={(e) => setIgId(e.target.value)} placeholder={en ? "Instagram ID (if it is not found automatically)" : "Instagram ID (nếu không tự tìm thấy)"} aria-label="Instagram ID" />
          </>
        )}
        {(ch.key === "zalo" || ch.key === "threads") && (
          <button type="button" className="btn btn-primary" disabled={busy || serverBlocked} onClick={connectOAuth}>
            {connected ? (en ? "Add or reconnect an account" : "Thêm hoặc kết nối lại tài khoản") : ch.key === "zalo" ? (en ? "Connect Zalo OA" : "Kết nối Zalo OA") : en ? "Connect Threads" : "Kết nối Threads"}
          </button>
        )}
        {connected && ch.key === "threads" && (
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(async () => {
            const out = await api<{ results: { status: string }[] }>(`${base}/threads/sync`, { method: "POST" });
            return en ? `Synced ${out.results.length} comments` : `Đã đồng bộ ${out.results.length} bình luận`;
          })}>
            {en ? "Sync comments" : "Đồng bộ bình luận"}
          </button>
        )}
      </div>
      {connected && (ch.key === "zalo" || ch.key === "threads") && (
        <p className="shop-muted">
          {en ? `To add another account, sign in to it on ${ch.title} in this browser first, then use the button above.` : `Muốn thêm tài khoản khác, hãy đăng nhập tài khoản đó trên ${ch.title} trong trình duyệt này trước, rồi bấm nút trên.`}
        </p>
      )}

      {insights && (
        <div className="shop-kpis" aria-label={en ? `Insights for ${insights.account}` : `Thống kê ${insights.account}`}>
          <div>
            <span>{en ? "Account" : "Tài khoản"}</span>
            <strong>{insights.account}</strong>
          </div>
          {Object.entries(insights.insights).map(([k, v]) => (
            <div key={k}>
              <span>{(en ? INSIGHT_EN : INSIGHT_LABEL)[k] ?? k}</span>
              <strong>{v.toLocaleString(en ? "en-US" : "vi-VN")}</strong>
            </div>
          ))}
        </div>
      )}

      {ch.key === "zalo" && connected && ch.accounts[0] && <ZnsPanel shop={shop} accounts={ch.accounts} reload={reload} lang={lang} />}

      {ch.mode === "mock" && connected && (
        <details className="shop-details">
          <summary>{en ? "Simulate an incoming customer message (trial mode)" : "Mô phỏng khách nhắn tới (chế độ thử nghiệm)"}</summary>
          <div className="shop-chat-input">
            <input value={sim} onChange={(e) => setSim(e.target.value)} aria-label={en ? `Test message ${ch.title}` : `Tin nhắn thử ${ch.title}`} />
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy || !sim.trim()}
              onClick={() => run(async () => {
                const out = await api<{ results: { status: string }[] }>(`${base}/${ch.key}/simulate`, { method: "POST", json: { kind: ch.key === "threads" ? "comment" : "message", text: sim } });
                return en ? `Result: ${out.results.map((r) => r.status).join(", ")}. See Inbox or Comments.` : `Kết quả: ${out.results.map((r) => r.status).join(", ")} — xem ở Hộp thư / Bình luận`;
              })}
            >
              {en ? "Send test" : "Gửi thử"}
            </button>
          </div>
        </details>
      )}
    </Card>
  );
}

const CHANNEL_EN: Record<string, { description: string; steps: string[]; limits: string[]; review: string[] }> = {
  facebook: {
    description: "Reply on Messenger, turn a comment into a private message, publish or schedule posts, and draft Page ads.",
    steps: [
      "Click Connect with Facebook and sign in with the account that manages the Page.",
      "Choose the shop Page. Nana saves the connection and starts receiving messages.",
      "Pasting a Page ID and token is only for developers.",
    ],
    limits: [
      "Messenger allows free replies for 24 hours after the customer’s last message. Older message tags (CONFIRMED_EVENT_UPDATE, ACCOUNT_UPDATE, POST_PURCHASE_UPDATE) have been blocked by Meta since 27/04/2026.",
    ],
    review: [
      "App Review and Advanced Access for pages_messaging, pages_manage_engagement, pages_manage_posts, and pages_read_engagement.",
      "Business Verification when serving another customer’s Page.",
    ],
  },
  instagram: {
    description: "Reply to Instagram Direct, turn a comment into a private message, and publish photos and Reels.",
    steps: [
      "Switch Instagram to a professional account (Business or Creator) and link it to the shop’s Facebook Page.",
      "Connect the Page in Content first. The Page access token is shared with Instagram.",
      "In the Meta app, add Instagram → API setup with Facebook login, and register Instagram webhooks (messages, messaging_postbacks, comments) with the callback URL below.",
      "Turn on message access in Instagram → Settings → Messages and story replies → Connected tools.",
      "Connect Instagram. Nana looks up the Instagram account linked to the Page.",
    ],
    limits: [
      "Meta does not support One-Time Notification or Sponsored Messages for the Instagram Messaging API.",
      "Instagram supports only 1:1 conversations with a customer.",
      "The Instagram Content Publishing API has no scheduled publish. Nana publishes when you confirm.",
      "A message can be sent only after the customer messages or comments first. A private reply is one message, within 7 days.",
    ],
    review: [
      "App Review and Advanced Access: instagram_manage_messages, instagram_manage_comments, instagram_content_publish, instagram_basic.",
      "Business Verification is required for Advanced Access when serving customer accounts.",
      "Human Agent is optional, needs Business Verification, and lets a person reply within 7 days.",
      "Comment webhooks need Advanced Access, and the Instagram account must be public.",
    ],
  },
  zalo: {
    description: "Reply to customers who message the shop’s Zalo Official Account. Order notices via ZNS are optional and billed.",
    steps: [
      "Create an app at developers.zalo.me, enable Official Account API, and set the OAuth callback URL below.",
      "In Webhook, set the webhook URL below, select message and follow events, and copy the OA Secret Key onto the Nana server.",
      "Connect Zalo OA. An OA admin signs in to Zalo and allows access (OAuth v4 + PKCE).",
      "Nana renews the access token (25 hours) with the refresh token (3 months, single use).",
    ],
    limits: [
      "Nana does not automate personal Zalo. Only a Zalo Official Account through the official API.",
      "An OA can message only people who have interacted. Consultation messages need an interaction within 7 days.",
      "Zalo OA has no post comments API for automated replies.",
    ],
    review: [
      "Create the app on Zalo for Developers, activate it, and register Official Account API.",
      "The OA needs verification (-221) and a matching service plan (-224) for some features.",
      "Verify the webhook domain on Zalo for Developers.",
      "ZNS needs an approved template. Try development mode first.",
    ],
  },
  threads: {
    description: "Publish Threads posts, read and reply to comments on the shop’s posts, and view basic insights.",
    steps: [
      "Create a Meta app, add the Access the Threads API use case, and set the OAuth redirect URI below.",
      "Add the shop’s Threads account as a Threads tester while the app is not yet approved.",
      "Connect Threads and allow publishing, reading and replying to comments, and insights.",
      "Optional: enable replies webhooks with the callback URL below. Otherwise sync comments.",
    ],
    limits: [
      "The Threads API has no direct messages, so Nana cannot receive or send an inbox.",
      "There is no private reply. Every Threads reply is public.",
      "The Threads API has no scheduled publish. Nana publishes when you confirm.",
      "Nana can reply only to the shop’s own posts unless threads_keyword_search or threads_manage_mentions is granted.",
    ],
    review: [
      "Use case Access the Threads API in the Meta app, and App Review for threads_content_publish, threads_read_replies, threads_manage_replies, and threads_manage_insights.",
      "Until approval, only Threads testers can connect.",
      "Reply webhooks need Advanced Access, Business Verification, and a public Threads account. Otherwise use Sync comments.",
    ],
  },
};

const INSIGHT_LABEL: Record<string, string> = {
  views: "Lượt xem",
  likes: "Lượt thích",
  replies: "Bình luận",
  reposts: "Đăng lại",
  quotes: "Trích dẫn",
  followers_count: "Người theo dõi",
};
const INSIGHT_EN: Record<string, string> = {
  views: "Views",
  likes: "Likes",
  replies: "Replies",
  reposts: "Reposts",
  quotes: "Quotes",
  followers_count: "Followers",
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
const CAP_LABEL_EN: Record<string, string> = {
  orders: "Orders",
  products: "Products",
  reviews: "Review replies",
  chat: "Buyer chat",
  video: "Video",
  webhooks: "Realtime push",
};
const CAP_TONE: Record<string, "ok" | "warn" | "bad" | "muted"> = { available: "ok", flagged: "warn", not_possible: "bad", deferred: "muted", unverified: "muted" };
const CAP_TEXT: Record<string, string> = { available: "Có", flagged: "Tắt (cờ tính năng)", not_possible: "Không thể", deferred: "Chưa làm", unverified: "Chưa xác minh" };
const CAP_TEXT_EN: Record<string, string> = { available: "Available", flagged: "Off (feature flag)", not_possible: "Not possible", deferred: "Not built", unverified: "Unverified" };
const WARN_TEXT: Record<string, string> = {
  reauth_required: "Cần uỷ quyền lại",
  revoked: "Đã ngắt kết nối",
  authorization_expiring: "Uỷ quyền sắp hết hạn",
};
const WARN_EN: Record<string, string> = {
  reauth_required: "Reauthorize",
  revoked: "Disconnected",
  authorization_expiring: "Authorization expiring",
};

function summarize(res: unknown, lang: Lang = "vi"): string {
  if (!res || typeof res !== "object") return lang === "en" ? "done" : "xong";
  const parts = Object.entries(res as Record<string, unknown>)
    .filter(([k, v]) => k !== "account" && v && typeof v === "object")
    .flatMap(([, v]) => Object.entries(v as Record<string, unknown>).map(([k, n]) => `${k}: ${String(n)}`));
  return parts.length ? parts.join(" · ") : lang === "en" ? "done" : "xong";
}

function fmt(d: string | null, lang: Lang = "vi"): string {
  return d ? new Date(d).toLocaleString(lang === "en" ? "en-US" : "vi-VN") : "—";
}

function Reviews({ shop, channel, account, lang }: { shop: ShopSummary; channel: string; account: Account; lang: Lang }) {
  const en = lang === "en";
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
      <h4>{en ? "Product reviews — AI drafts, you approve before sending" : "Đánh giá sản phẩm — AI soạn nháp, bạn duyệt mới gửi"}</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <button type="button" className="btn btn-secondary" onClick={() => run(en ? "Reviews synced" : "Đã đồng bộ đánh giá", () => api(`${base}/sync/reviews`, { method: "POST" }))}>
        {en ? "Sync reviews" : "Đồng bộ đánh giá"}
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
              <p>{r.text || <i>{en ? "(rating only)" : "(chỉ chấm sao)"}</i>}</p>
              {!done && (
                <>
                  <textarea rows={3} value={text} placeholder={en ? "Click Draft for an AI suggestion, or write your own" : "Bấm «Soạn nháp» để AI gợi ý, hoặc tự viết"} onChange={(e) => setEdits({ ...edits, [r.id]: e.target.value })} />
                  <div className="shop-post-actions">
                    <button type="button" className="btn btn-secondary" onClick={() => run(en ? "Draft saved" : "Đã soạn nháp", () => api(`${base}/reviews/${r.id}/draft`, { method: "POST" }))}>
                      {en ? "Draft" : "Soạn nháp"}
                    </button>
                    <button type="button" className="btn btn-primary" disabled={!text.trim()} onClick={() => run(en ? "Reply sent" : "Đã gửi trả lời", () => api(`${base}/reviews/${r.id}/approve`, { method: "POST", json: { text } }))}>
                      {en ? "Approve and send" : "Duyệt & gửi"}
                    </button>
                    <button type="button" className="btn btn-secondary" onClick={() => run(en ? "Skipped" : "Đã bỏ qua", () => api(`${base}/reviews/${r.id}/skip`, { method: "POST" }))}>
                      {en ? "Skip" : "Bỏ qua"}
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

function Chat({ shop, channel, account, lang }: { shop: ShopSummary; channel: string; account: Account; lang: Lang }) {
  const en = lang === "en";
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
      <h4>{en ? "Lazada chat — Nana drafts, you send" : "Chat Lazada — NaNa chỉ soạn nháp, bạn bấm gửi"}</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      <button type="button" className="btn btn-secondary" onClick={() => run(en ? "Chat history synced" : "Đã đồng bộ lịch sử chat", () => api(`${base}/chat/sync`, { method: "POST" }))}>
        {en ? "Sync chat history" : "Đồng bộ lịch sử chat"}
      </button>
      <ul className="shop-list">
        {(list.data?.sessions ?? []).map((s) => {
          const text = edits[s.id] ?? s.draft_text;
          return (
            <li key={s.id} style={{ display: "block" }}>
              <b>{s.title || (en ? `Customer #${s.id}` : `Khách #${s.id}`)}</b> {s.unread > 0 && <Badge tone="warn">{s.unread} {en ? "unread" : "chưa đọc"}</Badge>} {s.needs_human && <Badge tone="bad">{en ? "Needs a person" : "Cần người trả lời"}</Badge>}
              <textarea rows={2} value={text} placeholder={en ? "Reply draft" : "Nháp trả lời"} onChange={(e) => setEdits({ ...edits, [s.id]: e.target.value })} />
              <div className="shop-post-actions">
                <button type="button" className="btn btn-secondary" onClick={() => run(en ? "Draft saved" : "Đã soạn nháp", () => api(`${base}/chat/sessions/${s.id}/draft`, { method: "POST" }))}>
                  {en ? "Draft" : "Soạn nháp"}
                </button>
                <button type="button" className="btn btn-primary" disabled={!text.trim()} onClick={() => run(en ? "Sent" : "Đã gửi", () => api(`${base}/chat/sessions/${s.id}/send`, { method: "POST", json: { text } }))}>
                  {en ? "Send" : "Gửi"}
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function MarketCard({ shop, m, reload, lang }: { shop: ShopSummary; m: Marketplace; reload: () => void; lang: Lang }) {
  const en = lang === "en";
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await fn();
      setMsg({ kind: "ok", text: `${label}: ${summarize(res, lang)}` });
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
    <Card title={m.name} actions={m.configured ? <Badge tone="ok">{en ? "Ready" : "Sẵn sàng"}</Badge> : <Badge tone="warn">{en ? "Server not configured" : "Chưa cấu hình máy chủ"}</Badge>}>
      {!m.configured && <Notice kind="info">{en ? "Server is missing configuration: " : "Máy chủ thiếu cấu hình: "}{m.missing_config.join(", ")}</Notice>}
      {m.channel === "shopee" && chat && (
        <Notice kind="info">
          {en ? "Shopee buyer chat is not available in Nana: " : "Shopee không có chat người mua trong NaNa: "}{chat.reason}
        </Notice>
      )}
      <p>
        {Object.entries(m.capabilities).map(([k, c]) => (
          <span key={k} title={c.reason} style={{ marginRight: 8 }}>
            <Badge tone={CAP_TONE[c.status] ?? "muted"}>
              {(en ? CAP_LABEL_EN : CAP_LABEL)[k] ?? k}: {(en ? CAP_TEXT_EN : CAP_TEXT)[c.status] ?? c.status}
            </Badge>
          </span>
        ))}
      </p>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy || !m.configured} onClick={connect}>
          {m.accounts.length ? (en ? "Connect another or reauthorize" : "Kết nối thêm / uỷ quyền lại") : en ? `Connect ${m.name}` : `Kết nối ${m.name}`}
        </button>
      </div>
      {m.accounts.map((a) => {
        const base = `/shops/${shop.id}/marketplaces/${m.channel}/accounts/${a.id}`;
        return (
          <div key={a.id} className="shop-card" style={{ marginTop: 12 }}>
            <b>{a.name || a.external_shop_id}</b> <Badge tone={a.status === "connected" ? "ok" : "bad"}>{a.status}</Badge>{" "}
            {a.warnings.map((w) => (
              <Badge key={w} tone="warn">{(en ? WARN_EN : WARN_TEXT)[w] ?? w}</Badge>
            ))}
            <p>
              {en ? "Authorized until" : "Uỷ quyền đến"}: {fmt(a.authorized_until, lang)} · {en ? "Order sync" : "Đồng bộ đơn"}: {fmt(a.last_order_sync_at, lang)} · {en ? "Product sync" : "Đồng bộ sản phẩm"}: {fmt(a.last_product_sync_at, lang)}
            </p>
            {a.last_error && <Notice kind="error">{a.last_error}</Notice>}
            <div className="shop-post-actions">
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act(en ? "Orders" : "Đơn hàng", () => api(`${base}/sync/orders`, { method: "POST", json: { days: 15 } }))}>
                {en ? "Sync orders" : "Đồng bộ đơn hàng"}
              </button>
              <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act(en ? "Products" : "Sản phẩm", () => api(`${base}/sync/products`, { method: "POST", json: {} }))}>
                {en ? "Sync products into shop knowledge" : "Đồng bộ sản phẩm vào Kiến thức Shop"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={() => window.confirm(en ? "Disconnecting deletes the stored token. Continue?" : "Ngắt kết nối sẽ xoá token đã lưu. Tiếp tục?") && act(en ? "Disconnect" : "Ngắt kết nối", () => api(base, { method: "DELETE" }))}
              >
                {en ? "Disconnect" : "Ngắt kết nối"}
              </button>
            </div>
            {m.capabilities.reviews?.enabled && a.status === "connected" && <Reviews shop={shop} channel={m.channel} account={a} lang={lang} />}
            {chat?.enabled && a.status === "connected" && <Chat shop={shop} channel={m.channel} account={a} lang={lang} />}
          </div>
        );
      })}
    </Card>
  );
}

/** Facebook remembers the Pages ticked last time and returns only those until the owner edits that choice. */
function FacebookMorePagesHint({ lang }: { lang: Lang }) {
  return (
    <p className="shop-muted">
      {lang === "en"
        ? "Missing a Page? Facebook only returns the Pages you ticked last time. In the Facebook window choose Edit settings, tick every Page you need, and keep the ones already in use ticked."
        : "Thiếu Page? Facebook chỉ trả những Page bạn đã tick lần trước. Ở cửa sổ Facebook, bấm Chỉnh sửa cài đặt, tick mọi Page cần dùng và giữ nguyên tick các Page đang chạy."}
    </p>
  );
}

function FacebookLoginButton({ shop, connected, disabled, lang, label }: { shop: ShopSummary; connected: boolean; disabled: boolean; lang: Lang; label?: string }) {
  const en = lang === "en";
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ authorize_url: string }>(`/shops/${shop.id}/facebook/oauth/login`, { method: "POST", json: {} });
      window.location.assign(out.authorize_url);
    } catch (e) {
      setError(errMsg(e));
      setBusy(false);
    }
  };
  return (
    <>
      <button type="button" className="btn btn-primary" disabled={busy || disabled} onClick={() => void start()}>
        {label ?? (connected ? (en ? "Add or reconnect a Page" : "Thêm hoặc kết nối lại Page") : en ? "Connect with Facebook" : "Kết nối bằng Facebook")}
      </button>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
    </>
  );
}

function FacebookDeveloperConnect({ shop, lang, onDone }: { shop: ShopSummary; lang: Lang; onDone: () => void }) {
  const en = lang === "en";
  const [pageId, setPageId] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/shops/${shop.id}/pages`, { method: "POST", json: { page_id: pageId.trim(), access_token: token.trim() } });
      setToken("");
      notifySocialChannels();
      onDone();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="shop-details">
      <summary>{en ? "For developers" : "Cho nhà phát triển"}</summary>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <Field label="Page ID">
        <input value={pageId} onChange={(e) => setPageId(e.target.value)} inputMode="numeric" />
      </Field>
      <Field label="Page access token" hint={en ? "Stored encrypted and never shown again." : "Token được mã hóa khi lưu và không hiện lại."}>
        <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} />
      </Field>
      <button type="button" className="btn btn-secondary" disabled={busy || !pageId.trim() || !token.trim()} onClick={() => void submit()}>
        {en ? "Connect with token" : "Kết nối bằng token"}
      </button>
    </details>
  );
}

function FacebookPagePicker({ shop, pick, lang, onDone }: { shop: ShopSummary; pick: string; lang: Lang; onDone: () => void }) {
  const en = lang === "en";
  const pages = useAsync(() => api<{ pages: PickPage[] }>(`/shops/${shop.id}/facebook/oauth/pages?pick=${encodeURIComponent(pick)}`), [shop.id, pick]);
  const [ticked, setTicked] = useState<string[]>([]);
  const [busy, setBusy] = useState("");
  const [done, setDone] = useState<string[]>([]);
  const [failed, setFailed] = useState<Record<string, string>>({});
  const list = pages.data?.pages ?? [];
  const waiting = pagesToTick(list, done);
  const allTicked = waiting.length > 0 && waiting.every((id) => ticked.includes(id));

  const connectTicked = async () => {
    const ids = list.map((p) => p.page_id).filter((id) => ticked.includes(id));
    const errors: Record<string, string> = {};
    const connected = [...done];
    setFailed({});
    // One at a time: every connection rewrites the same saved list, and one failure must not stop the rest.
    for (const id of ids) {
      setBusy(id);
      try {
        await api(`/shops/${shop.id}/facebook/oauth/pages?pick=${encodeURIComponent(pick)}`, { method: "POST", json: { page_id: id } });
        connected.push(id);
        setDone([...connected]);
      } catch (e) {
        errors[id] = errMsg(e);
        setFailed({ ...errors });
      }
    }
    setBusy("");
    setTicked(Object.keys(errors));
    notifySocialChannels();
    if (Object.keys(errors).length === 0) onDone();
  };

  const status = (page: PickPage) => {
    if (busy === page.page_id) return <Badge tone="warn">{en ? "Connecting…" : "Đang kết nối…"}</Badge>;
    if (done.includes(page.page_id) || page.state === "connected") return <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge>;
    if (page.state === "reconnect") return <Badge tone="warn">{en ? "Reconnect" : "Cần kết nối lại"}</Badge>;
    if (page.state === "taken") return <Badge tone="warn">{en ? "Used by another shop" : "Đang ở shop khác"}</Badge>;
    return null;
  };
  return (
    <Card title={en ? "Choose your Facebook Pages" : "Chọn Page Facebook"}>
      <p className="shop-muted">{en ? "Tick every Page you want, then connect them together. Nana drafts a profile for each Page from its introduction, posts and website. Check and confirm it under Knowledge." : "Tick các Page muốn dùng rồi nối một lượt. Nana soạn sẵn hồ sơ riêng cho từng Page từ phần giới thiệu, bài viết và trang web. Bạn vào mục Kiến thức kiểm tra rồi xác nhận."}</p>
      {pages.error && <Notice kind="error">{pages.error}</Notice>}
      {waiting.length > 1 && (
        <label className="shop-check">
          <input type="checkbox" checked={allTicked} disabled={Boolean(busy)} onChange={() => setTicked(allTicked ? [] : waiting)} /> {en ? `Select all (${waiting.length})` : `Chọn tất cả (${waiting.length})`}
        </label>
      )}
      {list.length > 0 && (
        <ul className="shop-list">
          {list.map((page) => (
            <li key={page.page_id}>
              <span>
                <label className="shop-check">
                  <input
                    type="checkbox"
                    checked={ticked.includes(page.page_id)}
                    disabled={Boolean(busy) || page.state === "taken" || done.includes(page.page_id)}
                    onChange={(e) => setTicked(e.target.checked ? [...ticked, page.page_id] : ticked.filter((id) => id !== page.page_id))}
                  />{" "}
                  <strong>{page.name}</strong>
                </label>
                <div className="shop-muted">ID {page.page_id}</div>
                {failed[page.page_id] && <div className="shop-err-text">{failed[page.page_id]}</div>}
              </span>
              {status(page)}
            </li>
          ))}
        </ul>
      )}
      {pages.data && list.length === 0 && <p className="shop-muted">{en ? "No Page was returned." : "Facebook không trả Page nào."}</p>}
      {pages.data && <FacebookMorePagesHint lang={lang} />}
      <div className="shop-post-actions">
        {list.length > 0 && (
          <button type="button" className="btn btn-primary" disabled={Boolean(busy) || ticked.length === 0} onClick={() => void connectTicked()}>
            {busy ? (en ? "Connecting…" : "Đang kết nối…") : en ? `Connect ${ticked.length} selected` : `Kết nối ${ticked.length} Page đã chọn`}
          </button>
        )}
        {done.length > 0 && <button type="button" className="btn btn-secondary" disabled={Boolean(busy)} onClick={onDone}>{en ? "Done" : "Xong"}</button>}
        {(pages.data || pages.error) && <FacebookLoginButton shop={shop} connected disabled={Boolean(busy)} lang={lang} label={en ? "Choose Pages on Facebook again" : "Chọn lại Page trên Facebook"} />}
      </div>
    </Card>
  );
}

function SocialChannels({ shop, goto, lang }: { shop: ShopSummary; goto: (t: string) => void; lang: Lang }) {
  const en = lang === "en";
  const [params] = useSearchParams();
  const data = useAsync(() => api<{ mode: "mock" | "live"; channels: ChannelInfo[] }>(`/shops/${shop.id}/channels`), [shop.id]);
  const [flash, setFlash] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    const oauth = params.get("oauth");
    if (!oauth) return;
    const name = CHANNELS[params.get("channel") as keyof typeof CHANNELS]?.label ?? "Kênh";
    setFlash(oauth === "ok" ? { kind: "ok", text: en ? `Connected ${name}` : `Đã kết nối ${name}` } : { kind: "error", text: en ? `Could not connect ${name}: ${params.get("message") ?? "unknown error"}` : `Không kết nối được ${name}: ${params.get("message") ?? "lỗi không xác định"}` });
  }, [params, en]);

  const reload = () => {
    data.reload();
    notifySocialChannels();
  };
  const connected = data.data?.channels.filter((c) => c.status !== "not_connected").length ?? 0;
  return (
    <div className="shop-stack">
      <Notice kind="info">
        {en
          ? `One inbox, one order list, and one knowledge base for every channel. Nana replies on Facebook, Instagram, Zalo OA, and Threads with the same shop information and the same AI message quota${data.data ? ` (${connected}/${data.data.channels.length} channels connected)` : ""}.`
          : `Một hộp thư, một danh sách đơn và một kho kiến thức cho mọi kênh: Nana trả lời khách trên Facebook, Instagram, Zalo OA và Threads bằng cùng thông tin shop, cùng hạn mức tin nhắn AI${data.data ? ` (đang kết nối ${connected}/${data.data.channels.length} kênh)` : ""}.`}
      </Notice>
      {flash && <Notice kind={flash.kind} onClose={() => setFlash(null)}>{flash.text}</Notice>}
      {params.get("fb_oauth") === "error" && (
        <Notice kind="error">{fbOAuthErrorMessage(params.get("reason"), lang === "en" ? "en" : "vi")}</Notice>
      )}
      {params.get("fb_pick") && <FacebookPagePicker shop={shop} pick={params.get("fb_pick") || ""} lang={lang} onDone={() => window.location.assign("/social-business?tab=channels")} />}
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <div className="shop-grid shop-grid-2">
        {data.data?.channels.map((c) => (
          <ChannelCard key={c.key} shop={shop} ch={c} fbPages={data.data?.channels.find((x) => x.key === "facebook")?.accounts ?? []} goto={goto} reload={reload} lang={lang} />
        ))}
      </div>
      {!data.data && !data.error && <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>}
    </div>
  );
}

/** Shops of the same login that were left out, usually because another Nana shop holds them. */
function skippedNote(skipped: string | null, lang: Lang): string {
  if (!skipped) return "";
  return lang === "en" ? ` ${skipped} skipped: already used by another Nana shop, or over the limit.` : ` Bỏ qua ${skipped} shop vì đang nối với shop Nana khác hoặc đã đủ số lượng.`;
}

function Marketplaces({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const en = lang === "en";
  const data = useAsync(() => api<{ mode: string; marketplaces: Marketplace[] }>(`/shops/${shop.id}/marketplaces`), [shop.id]);
  const params = new URLSearchParams(window.location.search);
  const status = params.get("status");
  const linked = Number(params.get("accounts"));
  const marketLinked = `${linked > 1 ? `${linked} shop ` : ""}${params.get("marketplace")}`;
  return (
    <div className="shop-stack">
      <Card title={en ? "Sales channels: Shopee and Lazada" : "Kênh bán hàng: Shopee & Lazada"}>
        <p>
          {en ? "Sync orders and products from the marketplace into Nana. Server mode: " : "Đồng bộ đơn hàng và sản phẩm từ sàn vào NaNa. Chế độ máy chủ: "}<Badge tone={data.data?.mode === "live" ? "warn" : "info"}>{data.data?.mode ?? "…"}</Badge>
        </p>
        {status === "connected" && <Notice kind="ok">{en ? `Connected ${marketLinked}.` : `Đã kết nối ${marketLinked}.`}{skippedNote(params.get("skipped"), lang)}</Notice>}
        {status === "error" && <Notice kind="error">{en ? `Connection failed (${params.get("code")}). Try Connect again.` : `Kết nối thất bại (${params.get("code")}). Thử lại từ nút «Kết nối».`}</Notice>}
        {data.error && <Notice kind="error">{data.error}</Notice>}
      </Card>
      {(data.data?.marketplaces ?? []).map((m) => (
        <MarketCard key={m.channel} shop={shop} m={m} reload={() => { data.reload(); notifySocialChannels(); }} lang={lang} />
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
      setFlash({ kind: "ok", text: `Đã kết nối ${Number(params.get("linked")) > 1 ? `${params.get("linked")} gian hàng ` : ""}TikTok Shop.${skippedNote(params.get("skipped"), "vi")} Đồng bộ đơn/sản phẩm hoặc mở Hộp thư để xem tin nhắn.` });
      status.reload();
      notifySocialChannels();
    } else {
      setFlash({ kind: "error", text: tiktokOAuthErrorMessage(params.get("reason"), "vi") });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const configured = caps.data?.configured ?? status.data?.configured ?? false;
  const missing = caps.data?.missing_config ?? status.data?.missing_config ?? [];
  const connections = (status.data?.connections ?? []).filter((c) => c.status !== "disconnected");
  const live = connections.filter((c) => c.status === "connected");

  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(true);
    setMsg(null);
    try {
      const res = await fn();
      setMsg({ kind: "ok", text: `${label}: ${summarize(res)}` });
      status.reload();
      notifySocialChannels();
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

  const syncNow = (one: string) =>
    act("Đồng bộ ngay", async () => {
      const orders = await api(`/tiktok-shop/shops/${shop.id}/sync/orders${one}`, { method: "POST" });
      const products = await api(`/tiktok-shop/shops/${shop.id}/sync/products${one}`, { method: "POST" });
      return { orders, products };
    });

  return (
    <div className="shop-stack">
      <Card
        title={
          <span>
            <span aria-hidden>🎵</span> TikTok Shop{" "}
            {live.length ? (
              <Badge tone="ok">{live.length > 1 ? `${live.length} gian hàng` : "Đã kết nối"}</Badge>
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
            {connections.length ? "Thêm hoặc uỷ quyền lại gian hàng" : "Kết nối TikTok Shop"}
          </button>
        </div>
        {connections.map((c) => {
          const one = `?connection_id=${c.id}`;
          return (
          <div key={c.id} className="shop-card" style={{ marginTop: 12 }}>
            <b>{c.shop_name || c.tiktok_shop_id}</b>{" "}
            <Badge tone={c.status === "connected" ? "ok" : "bad"}>{c.status}</Badge>{" "}
            {c.customer_service_enabled ? <Badge tone="ok">CS chat</Badge> : <Badge tone="muted">CS chờ duyệt</Badge>}
            <p>
              Shop ID: {c.tiktok_shop_id}
              {c.region ? ` · ${c.region}` : ""} · Đồng bộ đơn: {fmt(c.last_order_sync_at_iso)} · Đồng bộ sản phẩm:{" "}
              {fmt(c.last_product_sync_at_iso)}
              {c.authorization_expires_at_iso ? ` · Uỷ quyền đến: ${fmt(c.authorization_expires_at_iso)}` : ""}
            </p>
            {c.webhook && (
              <p className="shop-muted">
                Webhook: {c.webhook.address}
                {c.webhook.last_event_at
                  ? ` · Sự kiện gần nhất: ${c.webhook.last_event_type || "—"} (${c.webhook.last_event_status || "—"}) lúc ${fmt(c.webhook.last_event_at)}`
                  : " · Chưa nhận sự kiện"}
              </p>
            )}
            {c.last_error && <Notice kind="error">{c.last_error}</Notice>}
            <div className="shop-post-actions">
              <button type="button" className="btn btn-primary" disabled={busy || c.status !== "connected"} onClick={() => syncNow(one)}>
                Đồng bộ ngay
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || c.status !== "connected"}
                onClick={() => act("Đơn hàng", () => api(`/tiktok-shop/shops/${shop.id}/sync/orders${one}`, { method: "POST" }))}
              >
                Đồng bộ đơn hàng
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || c.status !== "connected"}
                onClick={() => act("Sản phẩm", () => api(`/tiktok-shop/shops/${shop.id}/sync/products${one}`, { method: "POST" }))}
              >
                Đồng bộ sản phẩm
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy || c.status !== "connected"}
                onClick={() => act("Webhook", () => api(`/tiktok-shop/shops/${shop.id}/webhooks/subscribe${one}`, { method: "POST" }))}
              >
                Đăng ký webhook
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                disabled={busy}
                onClick={() =>
                  window.confirm("Ngắt kết nối sẽ xoá token TikTok đã lưu. Tiếp tục?") &&
                  act("Ngắt kết nối", () => api(`/tiktok-shop/shops/${shop.id}/connection${one}`, { method: "DELETE" }))
                }
              >
                Ngắt kết nối
              </button>
            </div>
          </div>
          );
        })}
      </Card>
    </div>
  );
}

export default function ChannelsTab({ shop, goto, lang = "en" }: { shop: ShopSummary; goto: (t: string) => void; lang?: Lang }) {
  return (
    <>
      <SocialChannels shop={shop} goto={goto} lang={lang} />
      <TikTokShopCard shop={shop} />
      <Marketplaces shop={shop} lang={lang} />
    </>
  );
}

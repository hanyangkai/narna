import { useEffect, useRef, useState } from "react";
import { fillReply, quickMatches, type QuickReply } from "./care";
import "./care.css";
import { mergePosts } from "./posts";
import { api, fmtTime, notifySocialChannels, type Overview, type ShopSummary } from "./shopApi";
import { Badge, Card, ChannelBadge, ChannelFilter, errMsg, Field, Notice, useAsync, type Lang } from "./ui";

type Post = { id: number; page_pk: number | null; message: string; status: string; scheduled_at: string | null; published_at: string | null; error: string };
type Conv = { id: number; platform: string; psid: string; customer_name: string; account_name?: string; status: string; bot_paused: boolean; handoff_reason: string; last_text: string; last_message_at: string };
type Trace = { path?: string; level?: string; tokensIn?: number; tokensOut?: number; cachedTokens?: number; ms?: number };
type Msg = { id: number; role: string; text: string; created_at: string; trace?: Trace; handoff?: string; blockedReply?: string; sendError?: string };

const TRACE_PATH: Record<string, [string, string]> = {
  orders: ["Lấy từ đơn hàng của shop", "From the shop's orders"],
  faq: ["Lấy từ câu hỏi thường gặp", "From the shop's FAQ"],
  cache: ["Dùng lại câu trả lời đã kiểm tra", "Reused a checked reply"],
  rule: ["Theo quy tắc của shop", "From a shop rule"],
};

const BLOCKED: Record<string, [string, string]> = {
  unverified_price: ["giá không có trong dữ liệu shop", "price not in the shop's data"],
  unverified_discount: ["mức giảm giá shop không đưa ra", "discount the shop does not offer"],
  unverified_code: ["mã giảm giá không có thật", "unknown voucher code"],
  unknown_phone: ["số điện thoại lạ", "unknown phone number"],
  unknown_email: ["email lạ", "unknown email"],
  unknown_link: ["đường link lạ", "unknown link"],
  unverified_action: ["báo đã làm việc chưa xảy ra", "claims an action that did not happen"],
  internal_text: ["lộ chỉ dẫn nội bộ", "internal instructions"],
};

function ReplyTrace({ m, en }: { m: Msg; en: boolean }) {
  const t = m.trace;
  const parts: string[] = [];
  if (t?.path && TRACE_PATH[t.path]) parts.push(TRACE_PATH[t.path][en ? 1 : 0]);
  if (t?.tokensIn) parts.push(`${t.tokensIn + (t.tokensOut ?? 0)} token${t.cachedTokens ? ` (${t.cachedTokens} ${en ? "cached" : "dùng lại"})` : ""}`);
  if (t?.ms) parts.push(`${(t.ms / 1000).toFixed(1)} ${en ? "s" : "giây"}`);
  if (!parts.length && !m.blockedReply && !m.sendError) return null;
  return (
    <div className="shop-muted">
      {parts.join(" · ")}
      {m.blockedReply && (
        <div>
          {en ? "Held back: " : "Đã chặn: "}
          {(m.handoff && BLOCKED[m.handoff]?.[en ? 1 : 0]) ?? m.handoff}. {en ? "Draft: " : "Câu bị chặn: "}«{m.blockedReply}»
        </div>
      )}
      {m.sendError && <div>{en ? "Not sent: " : "Chưa gửi được: "}{m.sendError}</div>}
    </div>
  );
}

type Comment = { id: number; channel: string; from_name: string; message: string; status: string; dm_text: string; dm_sent: boolean; note: string; note_en: string; created_at: string };

const POST_STATUS: Record<string, { label: string; en: string; tone: "info" | "ok" | "warn" | "bad" | "muted" }> = {
  draft: { label: "Nháp", en: "Draft", tone: "muted" },
  scheduled: { label: "Đã lên lịch", en: "Scheduled", tone: "info" },
  published: { label: "Đã đăng", en: "Published", tone: "ok" },
  failed: { label: "Lỗi", en: "Failed", tone: "bad" },
};

const COMMENT_STATUS: Record<string, { label: string; en: string; tone: "info" | "ok" | "warn" | "bad" | "muted" }> = {
  replied: { label: "Đã trả lời + inbox", en: "Replied and messaged", tone: "ok" },
  ignored: { label: "Bỏ qua", en: "Ignored", tone: "muted" },
  skipped_spam: { label: "Spam", en: "Spam", tone: "warn" },
  skipped_quota: { label: "Hết hạn mức", en: "Quota used up", tone: "bad" },
  needs_human: { label: "Cần người", en: "Needs a person", tone: "warn" },
  skipped_gone: { label: "Bỏ qua - bình luận không còn tồn tại", en: "Skipped - comment no longer exists", tone: "muted" },
  error: { label: "Lỗi gửi", en: "Send failed", tone: "bad" },
};

function PageConnect({ shop, overview, onDone, lang }: { shop: ShopSummary; overview: Overview; onDone: () => void; lang: Lang }) {
  const en = lang === "en";
  const awaiting = overview.pages.find((p) => p.status === "awaiting_token");
  const [pageId, setPageId] = useState(awaiting?.page_id ?? "");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const connected = overview.pages.filter((p) => p.status === "connected");

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await api(`/shops/${shop.id}/pages`, { method: "POST", json: { page_id: pageId.trim(), access_token: token.trim() } });
      setToken("");
      onDone();
      notifySocialChannels();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card title="Facebook Page">
      {connected.map((p) => (
        <p key={p.id}>
          <strong>{p.name || p.page_id}</strong> <span className="shop-muted">({p.page_id})</span> <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge>{" "}
          <span className="shop-muted">token …{p.token_last4}</span>
        </p>
      ))}
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-post-actions">
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy}
          onClick={() => {
            setBusy(true);
            setError(null);
            void api<{ authorize_url: string }>(`/shops/${shop.id}/facebook/oauth/login`, { method: "POST", json: {} })
              .then((out) => window.location.assign(out.authorize_url))
              .catch((e) => { setError(errMsg(e)); setBusy(false); });
          }}
        >
          {connected.length ? (en ? "Reconnect with Facebook" : "Kết nối lại bằng Facebook") : en ? "Connect with Facebook" : "Kết nối bằng Facebook"}
        </button>
      </div>
      <details className="shop-details">
        <summary>{en ? "For developers" : "Cho nhà phát triển"}</summary>
        <div className="shop-form-row">
          <Field label="Page ID">
            <input value={pageId} onChange={(e) => setPageId(e.target.value)} inputMode="numeric" placeholder="1524703890722861" />
          </Field>
          <Field label="Page access token" hint={en ? "The token is encrypted when stored and is never shown again." : "Token được mã hóa khi lưu và không bao giờ hiển thị lại."}>
            <input type="password" autoComplete="off" value={token} onChange={(e) => setToken(e.target.value)} placeholder="EAAB…" />
          </Field>
          <button type="button" className="btn btn-secondary" disabled={busy || !pageId || !token} onClick={submit}>
            {connected.length ? (en ? "Update or add Page" : "Cập nhật / thêm Page") : en ? "Connect Page" : "Kết nối Page"}
          </button>
        </div>
      </details>
    </Card>
  );
}

export function Posts({ shop, overview, lang }: { shop: ShopSummary; overview: Overview; lang: Lang }) {
  const en = lang === "en";
  const pages = overview.pages.filter((p) => p.status === "connected");
  const [picked, setPicked] = useState<number | null>(null);
  const pagePk = pages.some((p) => p.id === picked) ? picked : pages[0]?.id ?? null;
  const posts = useAsync(() => api<{ posts: Post[] }>(`/shops/${shop.id}/posts`), [shop.id]);
  const [text, setText] = useState("");
  const [when, setWhen] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  // The post each action returns goes into the list at once; the next full list replaces it.
  const [fresh, setFresh] = useState<Post[]>([]);
  useEffect(() => setFresh([]), [posts.data]);
  const list = mergePosts(posts.data?.posts, fresh);
  const lock = useRef(false); // a second click can land before React has disabled the button
  const [busy, setBusy] = useState<string | null>(null);

  const run = async (key: string, fn: () => Promise<{ post: Post }>, okMsg: string) => {
    if (lock.current) return;
    lock.current = true;
    setBusy(key);
    setError(null);
    setInfo(null);
    try {
      const { post } = await fn();
      setFresh((all) => mergePosts(all, [post]));
      setInfo(okMsg);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      posts.reload(); // also after a failure: the post may now be marked as failed
      lock.current = false;
      setBusy(null);
    }
  };

  return (
    <Card title={en ? "Page posts" : "Bài đăng trên Page"}>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {info && <Notice kind="ok" onClose={() => setInfo(null)}>{info}</Notice>}
      <Field label={en ? "Write a new post" : "Soạn bài mới"}>
        <textarea rows={4} value={text} readOnly={busy === "save"} onChange={(e) => setText(e.target.value)} placeholder={en ? "Post text…" : "Nội dung bài đăng…"} />
      </Field>
      {pages.length > 1 && (
        <Field label={en ? "Publish on Page" : "Đăng lên Page"}>
          <select value={pagePk ?? ""} onChange={(e) => setPicked(Number(e.target.value))}>
            {pages.map((p) => <option key={p.id} value={p.id}>{p.name || p.page_id}</option>)}
          </select>
        </Field>
      )}
      <button
        type="button"
        className="btn btn-secondary"
        disabled={!text.trim() || busy !== null}
        onClick={() =>
          run("save", async () => {
            const saved = await api<{ post: Post }>(`/shops/${shop.id}/posts`, { method: "POST", json: { message: text, page_pk: pagePk } });
            setText("");
            return saved;
          }, en ? "Draft saved" : "Đã lưu bản nháp")
        }
      >
        {busy === "save" ? (en ? "Saving…" : "Đang lưu…") : en ? "Save draft" : "Lưu nháp"}
      </button>
      {posts.error && (
        <Notice kind="error">
          {en ? "The list could not be refreshed." : "Chưa tải lại được danh sách bài."}{" "}
          <button type="button" className="btn btn-secondary" onClick={posts.reload}>{en ? "Try again" : "Thử lại"}</button>
        </Notice>
      )}
      <ul className="shop-posts">
        {list.map((p) => (
          <li key={p.id} className="shop-post">
            <div className="shop-post-top">
              <Badge tone={POST_STATUS[p.status]?.tone ?? "muted"}>{en ? (POST_STATUS[p.status]?.en ?? p.status) : (POST_STATUS[p.status]?.label ?? p.status)}</Badge>
              {p.scheduled_at && p.status === "scheduled" && <span className="shop-muted">{en ? "posts at " : "đăng lúc "}{fmtTime(p.scheduled_at, lang)}</span>}
              {p.published_at && <span className="shop-muted">{fmtTime(p.published_at, lang)}</span>}
              {pages.length > 1 && <span className="shop-muted">{(overview.pages.find((x) => x.id === p.page_pk) ?? pages[0]).name}</span>}
            </div>
            <p className="shop-pre">{p.message}</p>
            {p.error && <p className="shop-err-text">{p.error}</p>}
            {(p.status === "draft" || p.status === "failed") && (
              <div className="shop-post-actions">
                <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={() => run(`publish:${p.id}`, () => api<{ post: Post }>(`/shops/${shop.id}/posts/${p.id}/publish`, { method: "POST" }), en ? "Published to the Page" : "Đã đăng lên Page")}>
                  {busy === `publish:${p.id}` ? (en ? "Publishing…" : "Đang đăng…") : en ? "Publish now" : "Đăng ngay"}
                </button>
                <input type="datetime-local" aria-label={en ? "Publish time" : "Thời gian đăng"} value={when[p.id] ?? ""} onChange={(e) => setWhen({ ...when, [p.id]: e.target.value })} />
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={!when[p.id] || busy !== null}
                  onClick={() =>
                    run(
                      `schedule:${p.id}`,
                      () => api<{ post: Post }>(`/shops/${shop.id}/posts/${p.id}/schedule`, { method: "POST", json: { scheduled_at: new Date(when[p.id]).toISOString() } }),
                      en ? "Scheduled" : "Đã lên lịch đăng",
                    )
                  }
                >
                  {en ? "Schedule" : "Lên lịch"}
                </button>
              </div>
            )}
          </li>
        ))}
      </ul>
      {posts.data && list.length === 0 && <p className="shop-muted">{en ? "No posts yet. You can also ask Nana to draft one." : "Chưa có bài viết. Bạn cũng có thể nhờ Nana soạn: «Soạn bài đăng về …»."}</p>}
    </Card>
  );
}

export function Inbox({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const en = lang === "en";
  const [filter, setFilter] = useState("");
  const [channel, setChannel] = useState("");
  const [sel, setSel] = useState<number | null>(null);
  const [reply, setReply] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [draftBusy, setDraftBusy] = useState(false);
  const convQuery = new URLSearchParams({ ...(filter === "unanswered" || filter === "has_phone" ? { view: filter } : filter ? { status: filter } : {}), ...(channel ? { channel } : {}) }).toString();
  const convs = useAsync(() => api<{ conversations: Conv[] }>(`/shops/${shop.id}/conversations${convQuery ? `?${convQuery}` : ""}`), [shop.id, convQuery]);
  const manyAccounts = new Set(convs.data?.conversations.map((c) => c.account_name).filter(Boolean)).size > 1;
  const thread = useAsync(
    () => (sel ? api<{ conversation: Conv; messages: Msg[] }>(`/shops/${shop.id}/conversations/${sel}`) : Promise.resolve(null)),
    [shop.id, sel],
  );
  const conv = thread.data?.conversation;
  const saved = useAsync(() => api<{ quick_replies: QuickReply[] }>(`/shops/${shop.id}/care/quick-replies`), [shop.id]);
  const offered = quickMatches(saved.data?.quick_replies ?? [], reply);

  const act = async (fn: () => Promise<unknown>, success?: string) => {
    setError(null);
    setOk(null);
    try {
      await fn();
      thread.reload();
      convs.reload();
      if (success) setOk(success);
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const draftReply = async () => {
    if (!conv) return;
    setDraftBusy(true);
    setError(null);
    setOk(null);
    try {
      const out = await api<{ draft: string; needs_human: boolean; reason: string }>(
        `/shops/${shop.id}/conversations/${conv.id}/draft`,
        { method: "POST" },
      );
      if (out.draft) {
        setReply(out.draft);
        setOk("Đã soạn nháp AI — bạn có thể sửa rồi gửi");
      } else {
        setOk(out.reason ? `Cần người xử lý: ${out.reason}` : "AI đề xuất chuyển người xử lý");
      }
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setDraftBusy(false);
    }
  };

  return (
    <Card
      title={en ? "Shared inbox" : "Hộp thư thống nhất"}
      actions={
        <>
          <ChannelFilter value={channel} onChange={(v) => { setChannel(v); setSel(null); }} label={en ? "Filter conversations by channel" : "Lọc hội thoại theo kênh"} allLabel={en ? "All channels" : "Tất cả kênh"} only={["facebook", "instagram", "zalo", "tiktok_shop"]} />
          <select aria-label={en ? "Filter conversations" : "Lọc hội thoại"} value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">{en ? "All" : "Tất cả"}</option>
            <option value="needs_human">{en ? "Needs a person" : "Cần người xử lý"}</option>
            <option value="open">{en ? "Open" : "Đang mở"}</option>
            <option value="unanswered">{en ? "Not answered yet" : "Chưa trả lời"}</option>
            <option value="has_phone">{en ? "Left a phone number" : "Có số điện thoại"}</option>
          </select>
        </>
      }
    >
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {ok && <Notice kind="ok" onClose={() => setOk(null)}>{ok}</Notice>}
      <div className="shop-inbox">
        <ul className="shop-convs">
          {convs.data?.conversations.map((c) => (
            <li key={c.id}>
              <button type="button" className={`shop-conv ${sel === c.id ? "shop-conv-active" : ""}`} onClick={() => setSel(c.id)}>
                <span className="shop-conv-top">
                  <strong>{c.customer_name || `${en ? "Customer" : "Khách"} …${c.psid.slice(-4)}`}</strong>
                  <ChannelBadge platform={c.platform} />
                  {c.status === "needs_human" ? <Badge tone="warn">{en ? "Needs a person" : "Cần người"}</Badge> : c.bot_paused ? <Badge tone="info">{en ? "You are chatting" : "Bạn đang chat"}</Badge> : null}
                </span>
                {manyAccounts && c.account_name && <span className="shop-muted shop-clip">{en ? "Sent to " : "Nhắn tới "}{c.account_name}</span>}
                <span className="shop-muted shop-clip">{c.last_text}</span>
              </button>
            </li>
          ))}
          {convs.data?.conversations.length === 0 && <li className="shop-muted">{en ? "No conversations yet. Threads has no private messages; Threads comments are on the Comments tab. In trial mode, load sample data from the business overview." : "Chưa có hội thoại. Threads không có tin nhắn riêng — bình luận Threads nằm ở tab «Bình luận». Ở chế độ thử nghiệm, mở «Tổng quan kinh doanh» để tải dữ liệu mẫu."}</li>}
        </ul>
        <div className="shop-thread">
          {!conv && <p className="shop-muted">{en ? "Select a conversation to read it and reply." : "Chọn một hội thoại để xem tin nhắn và trả lời khách."}</p>}
          {conv && thread.data && (
            <>
              <div className="shop-thread-head">
                <div>
                  <strong>{conv.customer_name || conv.psid}</strong> <ChannelBadge platform={conv.platform} />
                  {conv.handoff_reason && <div className="shop-muted">{en ? "Handoff reason: " : "Lý do chuyển người: "}{conv.handoff_reason}</div>}
                </div>
                <button
                  type="button"
                  className={`btn ${conv.bot_paused ? "btn-primary" : "btn-secondary"}`}
                  onClick={() => act(() => api(`/shops/${shop.id}/conversations/${conv.id}`, { method: "PATCH", json: { human_takeover: !conv.bot_paused } }))}
                >
                  {conv.bot_paused ? (en ? "Turn the bot back on" : "Bật lại bot") : en ? "Reply yourself (pause bot)" : "Tự trả lời (tắt bot)"}
                </button>
              </div>
              <div className="shop-thread-log">
                {thread.data.messages.map((m) => (
                  <div key={m.id} className={`shop-bubble shop-bubble-${m.role === "customer" ? "nana" : "owner"}`}>
                    <small>{m.role === "customer" ? (en ? "Customer" : "Khách") : m.role === "bot" ? "Bot" : en ? "You" : "Bạn"}</small>
                    <div>{m.text}</div>
                    {m.role === "bot" && <ReplyTrace m={m} en={en} />}
                  </div>
                ))}
              </div>
              <div className="shop-post-actions" style={{ marginBottom: 8 }}>
                <button type="button" className="btn btn-secondary" disabled={draftBusy} onClick={draftReply}>
                  {draftBusy ? "Đang soạn…" : "Soạn nháp AI"}
                </button>
              </div>
              {offered.length > 0 && (
                <div className="care-quick">
                  {offered.map((q) => (
                    <button key={q.id} type="button" className="btn btn-secondary btn-sm" onClick={() => setReply(fillReply(q.text, conv.customer_name, shop.name))}>
                      <strong>/{q.shortcut}</strong>&nbsp; {q.text.slice(0, 80)}
                    </button>
                  ))}
                </div>
              )}
              <form
                className="shop-chat-input"
                onSubmit={(e) => {
                  e.preventDefault();
                  if (!reply.trim()) return;
                  if (offered.length > 0) {  // Enter on "/gia" inserts the saved reply; the owner reads it, then sends
                    setReply(fillReply(offered[0].text, conv.customer_name, shop.name));
                    return;
                  }
                  const text = reply.trim();
                  act(async () => {
                    await api(`/shops/${shop.id}/conversations/${conv.id}/reply`, { method: "POST", json: { text } });
                    setReply("");
                  }, "Đã gửi trả lời");
                }}
              >
                <input value={reply} onChange={(e) => setReply(e.target.value)} placeholder={en ? "Reply, or type / for a saved reply (the bot pauses)…" : "Trả lời khách (bot sẽ tạm dừng), gõ / để chèn câu soạn sẵn…"} aria-label={en ? "Reply to customer" : "Trả lời khách"} />
                <button className="btn btn-primary" type="submit" disabled={!reply.trim()}>
                  {en ? "Send" : "Gửi"}
                </button>
              </form>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

function Comments({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const en = lang === "en";
  const [channel, setChannel] = useState("");
  const comments = useAsync(() => api<{ comments: Comment[] }>(`/shops/${shop.id}/comments${channel ? `?channel=${channel}` : ""}`), [shop.id, channel]);
  return (
    <Card
      title={en ? "Comments to private messages" : "Bình luận → Tin nhắn riêng"}
      actions={
        <>
          <ChannelFilter value={channel} onChange={setChannel} label={en ? "Filter comments by channel" : "Lọc bình luận theo kênh"} allLabel={en ? "All channels" : "Tất cả kênh"} only={["facebook", "instagram", "threads"]} />
          <button type="button" className="btn btn-secondary" onClick={comments.reload}>{en ? "Refresh" : "Làm mới"}</button>
        </>
      }
    >
      <p className="shop-muted">{en ? "When a customer comments asking for a price, Nana replies in public and sends a private message with the details on Facebook and Instagram. Threads has no private messages, so Nana replies under the comment. Spam is filtered and the quota is respected." : "Khi khách bình luận hỏi giá («giá sao shop», «ib giá»), Nana trả lời công khai và gửi tin nhắn riêng kèm thông tin (Facebook, Instagram). Threads không có tin nhắn riêng nên Nana trả lời công khai ngay dưới bình luận. Spam bị lọc, tuân thủ hạn mức."}</p>
      <div className="shop-table-wrap">
        <table className="shop-table">
          <thead>
            <tr>
              <th>{en ? "Channel" : "Kênh"}</th>
              <th>{en ? "Customer" : "Khách"}</th>
              <th>{en ? "Comment" : "Bình luận"}</th>
              <th>{en ? "Result" : "Kết quả"}</th>
              <th>{en ? "Private message" : "Tin nhắn riêng"}</th>
            </tr>
          </thead>
          <tbody>
            {comments.data?.comments.map((c) => (
              <tr key={c.id}>
                <td><ChannelBadge platform={c.channel} /></td>
                <td>{c.from_name || "—"}</td>
                <td>{c.message}</td>
                <td>
                  <Badge tone={COMMENT_STATUS[c.status]?.tone ?? "muted"}>{c.channel === "threads" && c.status === "replied" ? (en ? "Public reply sent" : "Đã trả lời công khai") : (en ? (COMMENT_STATUS[c.status]?.en ?? c.status) : (COMMENT_STATUS[c.status]?.label ?? c.status))}</Badge>
                  {c.note && <div className="shop-muted">{en ? c.note_en : c.note}</div>}
                </td>
                <td className="shop-pre">{c.dm_sent ? c.dm_text : c.channel === "threads" && c.status === "replied" ? (en ? "Public reply" : "Trả lời công khai") : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {comments.data?.comments.length === 0 && <p className="shop-muted">{en ? "No comments yet." : "Chưa có bình luận nào."}</p>}
    </Card>
  );
}

export default function ContentTab({ shop, overview, reloadOverview, lang = "en", section = "all" }: { shop: ShopSummary; overview: Overview; reloadOverview: () => void; lang?: Lang; section?: "posts" | "inbox" | "comments" | "all" }) {
  const en = lang === "en";
  const [sub, setSub] = useState<"posts" | "inbox" | "comments">(section === "all" ? "inbox" : section);
  useEffect(() => {
    if (section !== "all") setSub(section);
  }, [section]);
  return (
    <div className="shop-stack">
      <PageConnect shop={shop} overview={overview} onDone={reloadOverview} lang={lang} />
      {section === "all" && (
      <div className="shop-subtabs" role="tablist">
        {(
          [
            ["inbox", en ? "Inbox" : "Hộp thư"],
            ["comments", en ? "Comments" : "Bình luận"],
            ["posts", en ? "Posts" : "Bài đăng"],
          ] as const
        ).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={sub === k} type="button" className={`shop-subtab ${sub === k ? "active" : ""}`} onClick={() => setSub(k)}>
            {label}
          </button>
        ))}
      </div>
      )}
      {sub === "posts" && <Posts shop={shop} overview={overview} lang={lang} />}
      {sub === "inbox" && <Inbox shop={shop} lang={lang} />}
      {sub === "comments" && <Comments shop={shop} lang={lang} />}
    </div>
  );
}

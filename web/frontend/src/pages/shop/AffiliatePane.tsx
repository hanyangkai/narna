import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import "./affiliate.css";
import { api, fmtTime, vnd, type ShopSummary } from "./shopApi";
import {
  canApprove, CHANNEL_NAME, copyText, defaultSlot, isDue, MARKET_NAME, postLabel, recentMonths,
  type AfConnections, type AfItem, type AfPost, type AfRow, type AfToday, type AfTotal,
} from "./affiliate";
import { Badge, errMsg, Field, Notice, t, useAsync, type Lang } from "./ui";

type Goto = (tab: string, extra?: Record<string, string>) => void;
type PaneProps = { base: string; goto: Goto; lang: Lang; canAdmin: boolean };

export default function AffiliatePane({ shop, tab, goto, lang, canAdmin }: {
  shop: ShopSummary; tab: string; goto: Goto; lang: Lang; canAdmin: boolean;
}) {
  const props = { base: `/shops/${shop.id}/affiliate`, goto, lang, canAdmin };
  return (
    <div className="af">
      {tab === "af-create" ? <Create {...props} />
        : tab === "af-money" ? <Money {...props} />
        : tab === "af-connect" ? <Connect {...props} />
        : <Today {...props} />}
    </div>
  );
}

/** Runs one action at a time and keeps its error on screen. */
function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async (fn: () => Promise<void>) => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, error, run };
}

function CopyButton({ text, label, lang }: { text: string; label: string; lang: Lang }) {
  const [state, setState] = useState<"" | "ok" | "bad">("");
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState("ok");
    } catch {
      setState("bad");
    }
    window.setTimeout(() => setState(""), 2500);
  };
  return (
    <button type="button" className="btn btn-secondary" onClick={copy}>
      {state === "ok" ? t(lang, "Đã sao chép", "Copied") : state === "bad" ? t(lang, "Không sao chép được", "Could not copy") : label}
    </button>
  );
}

function StatusBadge({ post, lang }: { post: AfPost; lang: Lang }) {
  const [tone, vi, en] = ({
    draft: ["muted", "Bản nháp", "Draft"],
    approving: ["info", "Đang gửi, xem lại Page nếu chờ lâu", "Sending, check the Page if this stays"],
    scheduled: ["info", "Đã hẹn giờ", "Scheduled"],
    waiting: ["warn", "Chờ bạn đăng", "Waiting for you to post"],
    published: ["ok", "Đã đăng", "Posted"],
    failed: ["bad", "Lỗi đăng", "Failed"],
  } as const)[post.status];
  return <Badge tone={tone}>{t(lang, vi, en)}</Badge>;
}

const channelLabel = (channel: AfPost["channel"], lang: Lang) =>
  channel === "tiktok" ? t(lang, "Video TikTok", "TikTok video") : CHANNEL_NAME[channel];

const marketLabel = (key: string | null, lang: Lang) => MARKET_NAME[key ?? ""] ?? t(lang, "Trang khác", "Other site");

// --------------------------------------------------------------------------- today
function Today({ base, goto, lang }: PaneProps) {
  const [link, setLink] = useState("");
  const { data, error, reload } = useAsync(() => api<AfToday>(`${base}/today`), [base]);
  const action = useAction();
  const start = (e: FormEvent) => {
    e.preventDefault();
    goto("af-create", { link: link.trim() });
  };
  const posted = (id: number) => action.run(async () => {
    await api(`${base}/posts/${id}/posted`, { method: "POST" });
    reload();
  });
  const now = new Date();
  const nothing = data && !data.review.length && !data.failed.length && !data.best;
  return (
    <>
      <form className="af-hero" onSubmit={start}>
        <h2>{t(lang, "Dán link sản phẩm để tạo bài", "Paste a product link to create posts")}</h2>
        <label htmlFor="af-link">{t(lang, "Link từ Shopee, TikTok Shop hoặc Lazada", "Link from Shopee, TikTok Shop or Lazada")}</label>
        <div className="af-line">
          <input id="af-link" type="url" required pattern="https://.+" placeholder="https://" value={link} onChange={(e) => setLink(e.target.value)} />
          <button type="submit" className="btn btn-primary">{t(lang, "Tạo bài", "Create posts")}</button>
        </div>
      </form>
      {(error || action.error) && <Notice kind="error">{error || action.error}</Notice>}
      {data && (
        <>
          <section>
            <h2>{t(lang, "Cần bạn xem", "Needs you")}</h2>
            {nothing && <p className="shop-muted">{t(lang, "Chưa có gì cần xem.", "Nothing to look at yet.")}</p>}
            <div className="af-list">
              {data.failed.map((p) => (
                <div key={p.id} className="af-row">
                  <div><strong>{p.title}</strong><p className="shop-muted">{CHANNEL_NAME[p.channel]}: {p.error}</p></div>
                  <button type="button" className="btn btn-secondary" onClick={() => goto("af-create", { item: String(p.item_id) })}>{t(lang, "Xem lỗi", "Review")}</button>
                </div>
              ))}
              {data.review.map((r) => (
                <div key={r.item_id} className="af-row">
                  <div>
                    <strong>{r.title}</strong>
                    <p className="shop-muted">{t(lang, "Chờ duyệt", "To approve")}: {[...new Set(r.channels)].map((c) => CHANNEL_NAME[c]).join(", ")}</p>
                  </div>
                  <button type="button" className="btn btn-secondary" onClick={() => goto("af-create", { item: String(r.item_id) })}>{t(lang, "Xem và duyệt", "Review")}</button>
                </div>
              ))}
              {data.best && (
                <div className="af-row">
                  <div>
                    <strong>{t(lang, "Bài ra nhiều hoa hồng nhất tháng này", "Top post this month")}</strong>
                    <p className="shop-muted">{data.best.title}, {data.best.orders} {t(lang, "đơn", "orders")}, {vnd(data.best.waiting + data.best.approved)}</p>
                  </div>
                  <button type="button" className="btn btn-secondary" onClick={() => goto("af-money")}>{t(lang, "Xem hoa hồng", "See commission")}</button>
                </div>
              )}
            </div>
          </section>
          <section>
            <h2>{t(lang, "Lịch đăng", "Posting schedule")}</h2>
            {!data.upcoming.length && <p className="shop-muted">{t(lang, "Chưa có bài nào được duyệt để đăng.", "No approved posts yet.")}</p>}
            <div className="af-list">
              {data.upcoming.map((p) => (
                <div key={p.id} className="af-row">
                  <div>
                    <strong>{p.title}</strong>
                    <p className="shop-muted">
                      {channelLabel(p.channel, lang)}, {p.scheduled_at ? fmtTime(p.scheduled_at, lang) : t(lang, "đăng lúc nào cũng được", "any time")}
                      {p.status === "scheduled" && t(lang, ", tự đăng", ", posts by itself")}
                    </p>
                  </div>
                  {p.status === "waiting" && (
                    <div className="af-line">
                      {isDue(p, now) && <Badge tone="warn">{t(lang, "Tới giờ đăng", "Time to post")}</Badge>}
                      <ManualActions post={p} lang={lang} busy={action.busy} onPosted={() => posted(p.id)} />
                    </div>
                  )}
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </>
  );
}

function ManualActions({ post, lang, busy, onPosted }: { post: AfPost; lang: Lang; busy: boolean; onPosted: () => void }) {
  return (
    <>
      <CopyButton text={copyText(post)} label={t(lang, "Sao chép bài", "Copy post")} lang={lang} />
      {post.channel === "tiktok" && <CopyButton text={post.tracking_url} label={t(lang, "Sao chép link", "Copy link")} lang={lang} />}
      <button type="button" className="btn btn-secondary" disabled={busy} onClick={onPosted}>{t(lang, "Tôi đã đăng", "I posted it")}</button>
    </>
  );
}

// --------------------------------------------------------------------------- create
function Create(props: PaneProps) {
  const [params] = useSearchParams();
  const id = Number(params.get("item"));
  return id ? <Editor key={id} {...props} id={id} /> : <NewItem {...props} initial={params.get("link") ?? ""} />;
}

function NewItem({ base, goto, lang, initial }: PaneProps & { initial: string }) {
  const [form, setForm] = useState({ url: initial, name: "", price: "", rate: "", notes: "", own: false });
  const list = useAsync(() => api<{ items: AfItem[] }>(`${base}/items`), [base]);
  const { busy, error, run } = useAction();
  const set = (key: "url" | "name" | "price" | "rate" | "notes") => (e: { target: { value: string } }) =>
    setForm({ ...form, [key]: e.target.value });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      const item = await api<AfItem>(`${base}/items`, {
        method: "POST",
        json: {
          url: form.url.trim(), name: form.name.trim(), notes: form.notes.trim(), own_link: form.own,
          price: form.price ? Number(form.price) : null, commission_rate: form.rate ? Number(form.rate) : null,
        },
      });
      goto("af-create", { item: String(item.id) });
    });
  };
  return (
    <>
      <form className="af-box" onSubmit={submit}>
        <h2>{t(lang, "Sản phẩm bạn muốn giới thiệu", "The product you want to promote")}</h2>
        <div>
          <Field label={t(lang, "Link sản phẩm", "Product link")}>
            <input type="url" required pattern="https://.+" placeholder="https://" value={form.url} onChange={set("url")} />
          </Field>
          <Field label={t(lang, "Tên sản phẩm", "Product name")} hint={t(lang, "Để trống nếu link Shopee đã có tên.", "Leave empty when the Shopee link contains the name.")}>
            <input maxLength={255} value={form.name} onChange={set("name")} />
          </Field>
          <div className="af-fields">
            <Field label={t(lang, "Giá (đồng)", "Price (VND)")}>
              <input type="number" min={0} max={2000000000} step={1} inputMode="numeric" value={form.price} onChange={set("price")} />
            </Field>
            <Field label={t(lang, "Hoa hồng (%)", "Commission (%)")}>
              <input type="number" min={0} max={100} step="any" inputMode="decimal" value={form.rate} onChange={set("rate")} />
            </Field>
          </div>
          <Field label={t(lang, "Bạn biết gì về món này?", "What do you know about it?")}
            hint={t(lang, "Bài chỉ viết từ những gì bạn ghi ở đây, không tự bịa công dụng.", "Posts use only what you write here. Nothing is made up.")}>
            <textarea rows={4} maxLength={2000} value={form.notes} onChange={set("notes")} />
          </Field>
          <label className="af-check">
            <input type="checkbox" checked={form.own} onChange={(e) => setForm({ ...form, own: e.target.checked })} />
            <span>{t(lang, "Đây đã là link tiếp thị của tôi, dùng luôn cho mọi bài", "This is already my affiliate link, use it for every post")}</span>
          </label>
        </div>
        {error && <Notice kind="error">{error}</Notice>}
        <div>
          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? t(lang, "Đang viết 3 bản…", "Writing 3 drafts…") : t(lang, "Viết bài cho 3 kênh", "Write posts for 3 channels")}
          </button>
        </div>
      </form>
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {!!list.data?.items.length && (
        <section>
          <h2>{t(lang, "Sản phẩm gần đây", "Recent products")}</h2>
          <div className="af-list">
            {list.data.items.map((item) => (
              <div key={item.id} className="af-row">
                <div>
                  <strong>{item.name}</strong>
                  <p className="shop-muted">
                    {marketLabel(item.marketplace, lang)}, {item.posts.filter((p) => p.status === "published").length}/{item.posts.length} {t(lang, "bài đã đăng", "posted")}
                  </p>
                </div>
                <button type="button" className="btn btn-secondary" onClick={() => goto("af-create", { item: String(item.id) })}>{t(lang, "Mở", "Open")}</button>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}

type Edit = { body?: string; tracking_url?: string };

function Editor({ base, goto, lang, canAdmin, id }: PaneProps & { id: number }) {
  const [item, setItem] = useState<AfItem | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [edits, setEdits] = useState<Record<number, Edit>>({});
  const [later, setLater] = useState(true);
  const [when, setWhen] = useState(() => defaultSlot(new Date()));
  const { busy, error, run } = useAction();
  const loaded = useAsync(() => api<AfItem>(`${base}/items/${id}`), [base, id]);
  const connections = useAsync(() => api<AfConnections>(`${base}/connections`), [base]);
  useEffect(() => {
    if (loaded.data) setItem(loaded.data);
  }, [loaded.data]);

  if (loaded.error) return <Notice kind="error">{loaded.error}</Notice>;
  if (!item) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;

  const post = item.posts.find((p) => p.id === picked) ?? item.posts.find((p) => p.status === "draft") ?? item.posts[0];
  const edit = edits[post.id] ?? {};
  const editable = post.status === "draft" || post.status === "failed" || post.status === "waiting";
  const autoPosts = post.channel === "facebook" && !!connections.data?.facebook_page;
  const change = (patch: Edit) => setEdits({ ...edits, [post.id]: { ...edit, ...patch } });
  /** What the post will be once unsaved text is stored. */
  const pending = (p: AfPost): AfPost => ({ ...p, ...edits[p.id] });
  const ready = item.posts.map(pending).filter(canApprove);
  // Two posts on one channel should not go out in the same minute, so they are approved one at a time.
  const oneByOne = new Set(ready.map((p) => p.channel)).size < ready.length;
  const undecided = item.posts.some((p) => p.status === "draft" || p.status === "failed");

  const save = async () => {
    for (const [postId, patch] of Object.entries(edits)) {
      await api(`${base}/posts/${postId}`, { method: "PATCH", json: patch });
    }
    const fresh = await api<AfItem>(`${base}/items/${id}`);
    setItem(fresh);
    setEdits({});
  };
  const approve = (posts: AfPost[]) => run(async () => {
    await save();
    setItem(await api<AfItem>(`${base}/items/${id}/approve`, {
      method: "POST",
      json: { post_ids: posts.map((p) => p.id), scheduled_at: later ? new Date(when).toISOString() : null },
    }));
  });
  const makeLinks = () => run(async () => {
    await save();
    setItem(await api<AfItem>(`${base}/items/${id}/links`, { method: "POST" }));
  });
  const posted = () => run(async () => {
    await save();
    await api(`${base}/posts/${post.id}/posted`, { method: "POST" });
    setItem(await api<AfItem>(`${base}/items/${id}`));
  });
  const remove = () => run(async () => {
    await api(`${base}/items/${id}`, { method: "DELETE" });
    goto("af-create");
  });

  const facts = [
    marketLabel(item.marketplace, lang),
    item.price === null ? "" : vnd(item.price),
    item.commission_rate === null ? "" : `${t(lang, "hoa hồng", "commission")} ${item.commission_rate}%`,
  ].filter(Boolean).join(", ");
  const how = post.channel === "tiktok"
    ? t(lang, "Bạn quay và tự đăng video. Link đặt ở trang cá nhân hoặc giỏ hàng.", "You film and post the video. Put the link in your bio or product basket.")
    : autoPosts
      ? t(lang, `Tự đăng lên ${connections.data?.facebook_page} sau khi duyệt, kèm link ở cuối bài.`, `Posts to ${connections.data?.facebook_page} by itself after approval, with the link at the end.`)
      : t(lang, "Sau khi duyệt, bài nằm ở mục Hôm nay để bạn sao chép và đăng.", "After approval the post waits under Today for you to copy and post.");
  const unsaved = Object.keys(edits).length > 0;

  return (
    <>
      <div className="af-row">
        <div>
          <h2>{item.name}</h2>
          <p className="shop-muted">{facts}</p>
          {item.commission_per_order !== null && (
            <p><strong>{t(lang, "Khoảng", "About")} {vnd(item.commission_per_order)} {t(lang, "mỗi đơn", "per order")}</strong></p>
          )}
        </div>
        <button type="button" className="shop-link" onClick={() => goto("af-create")}>{t(lang, "Tạo bài khác", "New product")}</button>
      </div>

      <section className="af-box">
        <div className="af-line" role="group" aria-label={t(lang, "Chọn bài", "Choose a post")}>
          {item.posts.map((p) => (
            <button key={p.id} type="button" className="af-pick" aria-pressed={p.id === post.id} onClick={() => setPicked(p.id)}>{postLabel(item.posts, p)}</button>
          ))}
          <StatusBadge post={post} lang={lang} />
        </div>
        {post.error && <Notice kind="error">{post.error}</Notice>}
        <label htmlFor="af-body"><strong>{post.channel === "tiktok" ? t(lang, "Kịch bản video TikTok", "TikTok video script") : `${t(lang, "Bài cho", "Post for")} ${CHANNEL_NAME[post.channel]}`}</strong></label>
        <textarea id="af-body" rows={10} value={edit.body ?? post.body} readOnly={!editable} onChange={(e) => change({ body: e.target.value })} />
        <div className="af-linkbox">
          {post.link_error && <p className="shop-err-text">{post.link_error}</p>}
          <label htmlFor="af-own"><strong>{t(lang, "Link kiếm tiền của bài này", "This post's affiliate link")}</strong></label>
          <input id="af-own" type="url" placeholder="https://" value={edit.tracking_url ?? post.tracking_url} readOnly={!editable} onChange={(e) => change({ tracking_url: e.target.value.trim() })} />
          {!post.tracking_url && (
            <>
              <p className="shop-muted">
                {t(lang, `Tự tạo link ở Shopee hay sàn khác thì điền mã ${post.code} vào ô Sub ID, để có đơn là biết đến từ bài này.`,
                  `If you create the link yourself, put ${post.code} in Sub ID so sales can be matched to this post.`)}
              </p>
              <div className="af-line">
                {connections.data?.accesstrade.connected
                  ? <button type="button" className="btn btn-secondary" disabled={busy} onClick={makeLinks}>{t(lang, "Tạo lại link", "Try again")}</button>
                  : <button type="button" className="btn btn-secondary" onClick={() => goto("af-connect")}>{t(lang, "Nối Accesstrade để tự tạo link", "Connect Accesstrade to create links")}</button>}
              </div>
            </>
          )}
        </div>
        <p className="shop-muted">{how}</p>
        {post.status === "waiting" && (
          <div className="af-line"><ManualActions post={pending(post)} lang={lang} busy={busy} onPosted={posted} /></div>
        )}
        {unsaved && (
          <div><button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(save)}>{t(lang, "Lưu chỗ vừa sửa", "Save changes")}</button></div>
        )}
      </section>

      {error && <Notice kind="error">{error}</Notice>}
      {undecided && !canAdmin && <Notice kind="info">{t(lang, "Chủ shop hoặc quản trị viên sẽ duyệt bài.", "An owner or admin approves posts.")}</Notice>}
      {undecided && canAdmin && (
        <section className="af-list">
          <div className="af-line" role="radiogroup" aria-label={t(lang, "Giờ đăng", "When to post")}>
            <label className="af-check"><input type="radio" name="af-when" checked={later} onChange={() => setLater(true)} />{t(lang, "Hẹn giờ", "Schedule")}</label>
            {later && <input type="datetime-local" required aria-label={t(lang, "Ngày giờ đăng", "Date and time")} value={when} onChange={(e) => setWhen(e.target.value)} />}
            <label className="af-check"><input type="radio" name="af-when" checked={!later} onChange={() => setLater(false)} />{t(lang, "Đăng ngay", "Post now")}</label>
          </div>
          <div className="af-line">
            {!oneByOne && <button type="button" className="btn btn-primary" disabled={busy || !ready.length || (later && !when)} onClick={() => approve(ready)}>
              {ready.length > 1 ? t(lang, `Duyệt cả ${ready.length} bản`, `Approve all ${ready.length}`) : t(lang, "Duyệt", "Approve")}
            </button>}
            {ready.length > 1 && canApprove(pending(post)) && (
              <button type="button" className="btn btn-secondary" disabled={busy || (later && !when)} onClick={() => approve([post])}>
                {t(lang, `Chỉ duyệt ${postLabel(item.posts, post)}`, `Approve ${postLabel(item.posts, post)} only`)}
              </button>
            )}
            {item.posts.every((p) => p.status === "draft" || p.status === "failed") && (
              <button type="button" className="btn btn-ghost" disabled={busy} onClick={remove}>{t(lang, "Xóa sản phẩm này", "Delete this product")}</button>
            )}
          </div>
          {!ready.length && <p className="shop-muted">{t(lang, "Cần có link kiếm tiền trước khi duyệt.", "Add an affiliate link before approving.")}</p>}
        </section>
      )}
      {!undecided && (
        <div className="af-hero" role="status">
          <strong>{t(lang, "Đã duyệt hết", "All approved")}</strong>
          <div><button type="button" className="btn btn-secondary" onClick={() => goto("af-today")}>{t(lang, "Xem lịch đăng", "See the schedule")}</button></div>
        </div>
      )}
    </>
  );
}

// --------------------------------------------------------------------------- commission
function Money({ base, goto, lang }: PaneProps) {
  const [month, setMonth] = useState("");
  const [market, setMarket] = useState("");
  const [current, setCurrent] = useState("");
  const [note, setNote] = useState("");
  const action = useAction();
  const { data, error, reload } = useAsync(
    () => api<{ month: string; rows: AfRow[]; total: AfTotal }>(`${base}/commission?${new URLSearchParams({ ...(month && { month }), ...(market && { marketplace: market }) })}`),
    [base, month, market],
  );
  const connections = useAsync(() => api<AfConnections>(`${base}/connections`), [base]);
  useEffect(() => {
    if (data && !month) setCurrent(data.month);
  }, [data, month]);
  const sync = () => action.run(async () => {
    setNote("");
    const out = await api<{ new: number; updated: number; warning: string }>(`${base}/commission/sync`, { method: "POST" });
    setNote([t(lang, `Có ${out.new} giao dịch mới, ${out.updated} giao dịch cập nhật.`, `${out.new} new, ${out.updated} updated.`), out.warning].filter(Boolean).join(" "));
    reload();
    connections.reload();
  });
  const at = connections.data?.accesstrade;
  return (
    <>
      <div className="af-line">
        <select aria-label={t(lang, "Tháng", "Month")} value={month || current} onChange={(e) => setMonth(e.target.value)}>
          {current && recentMonths(current).map((m) => <option key={m} value={m}>{t(lang, "Tháng", "Month")} {m.slice(5)}/{m.slice(0, 4)}</option>)}
        </select>
        <select aria-label={t(lang, "Sàn", "Marketplace")} value={market} onChange={(e) => setMarket(e.target.value)}>
          <option value="">{t(lang, "Tất cả sàn", "All marketplaces")}</option>
          {Object.entries(MARKET_NAME).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
          <option value="other">{t(lang, "Khác", "Other")}</option>
        </select>
        {at?.connected && (
          <button type="button" className="btn btn-secondary" disabled={action.busy} onClick={sync}>
            {action.busy ? t(lang, "Đang đọc…", "Reading…") : t(lang, "Cập nhật từ Accesstrade", "Update from Accesstrade")}
          </button>
        )}
        {at?.last_sync_at && <span className="shop-muted">{t(lang, "Lần cuối", "Last update")} {fmtTime(at.last_sync_at, lang)}</span>}
      </div>
      {(error || action.error) && <Notice kind="error">{error || action.error}</Notice>}
      {note ? <Notice kind="ok">{note}</Notice> : at?.last_error && <Notice kind="info">{at.last_error}</Notice>}
      {data && (
        <>
          <section className="af-sums">
            <div>{t(lang, "Hoa hồng trong tháng", "Commission this month")}<strong>{vnd(data.total.commission)}</strong></div>
            <div>{t(lang, "Sàn đã duyệt", "Approved")}<strong>{vnd(data.total.approved)}</strong></div>
            <div>{t(lang, "Còn chờ, có thể bị hủy", "Waiting, may be cancelled")}<strong>{vnd(data.total.waiting)}</strong></div>
          </section>
          {data.total.rejected > 0 && <p className="shop-muted">{t(lang, "Sàn đã hủy", "Cancelled")} {vnd(data.total.rejected)}, {t(lang, "không tính vào tổng.", "not counted.")}</p>}
          {data.rows.length ? (
            <div className="shop-table-wrap">
              <table className="shop-table af-table">
                <thead>
                  <tr>
                    <th scope="col">{t(lang, "Bài đăng", "Post")}</th>
                    <th scope="col" className="af-num">{t(lang, "Số đơn", "Orders")}</th>
                    <th scope="col" className="af-num">{t(lang, "Còn chờ", "Waiting")}</th>
                    <th scope="col" className="af-num">{t(lang, "Đã duyệt", "Approved")}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((r) => (
                    <tr key={r.post_id ?? "none"}>
                      <th scope="row" style={{ textTransform: "none", letterSpacing: 0, fontSize: 14, color: "inherit" }}>
                        {r.title ?? t(lang, "Không rõ từ bài nào", "Post unknown")}
                        <p className="shop-muted">
                          {r.channel ? `${channelLabel(r.channel, lang)}, ${t(lang, "bán trên", "sold on")} ${marketLabel(r.marketplace, lang)}` : t(lang, "Đơn không mang mã của bài", "Orders without a post code")}
                        </p>
                      </th>
                      <td className="af-num" data-label={t(lang, "Số đơn", "Orders")}>{r.orders}</td>
                      <td className="af-num" data-label={t(lang, "Còn chờ", "Waiting")}>{vnd(r.waiting)}</td>
                      <td className="af-num" data-label={t(lang, "Đã duyệt", "Approved")}>{vnd(r.approved)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <div className="af-hero">
              <p>{t(lang, "Tháng này chưa có đơn nào được ghi nhận.", "No orders recorded for this month.")}</p>
              <div><button type="button" className="btn btn-secondary" onClick={() => goto("af-connect")}>{t(lang, "Nối nơi trả hoa hồng", "Connect a commission source")}</button></div>
            </div>
          )}
        </>
      )}
    </>
  );
}

// --------------------------------------------------------------------------- connections
function Connect({ base, goto, lang, canAdmin }: PaneProps) {
  const [key, setKey] = useState("");
  const [done, setDone] = useState("");
  const { data, error, reload } = useAsync(() => api<AfConnections>(`${base}/connections`), [base]);
  const action = useAction();
  const save = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      await api(`${base}/connections/accesstrade`, { method: "PUT", json: { api_key: key } });
      setKey("");
      reload();
    });
  };
  const disconnect = () => action.run(async () => {
    await api(`${base}/connections/accesstrade`, { method: "DELETE" });
    reload();
  });
  const upload = (file: File | undefined) => {
    if (!file) return;
    void action.run(async () => {
      setDone("");
      const out = await api<{ new: number; updated: number; matched: number }>(`${base}/commission/shopee-report`, { method: "POST", json: { csv: await file.text() } });
      setDone(t(lang, `Đã đọc ${out.new + out.updated} dòng, ${out.matched} dòng khớp với bài của bạn.`, `Read ${out.new + out.updated} rows, ${out.matched} matched to your posts.`));
      reload();
    });
  };
  if (error) return <Notice kind="error">{error}</Notice>;
  if (!data) return <p className="shop-muted">{t(lang, "Đang tải…", "Loading…")}</p>;
  const at = data.accesstrade;
  return (
    <>
      {action.error && <Notice kind="error">{action.error}</Notice>}
      {done && <Notice kind="ok">{done}</Notice>}
      <section>
        <h2>{t(lang, "Nơi trả hoa hồng", "Where commission comes from")}</h2>
        <div className="af-list">
          <div className="af-row">
            <div>
              <strong>Accesstrade</strong> {at.connected && <Badge tone="ok">{t(lang, "Đã nối", "Connected")}</Badge>}
              <p className="shop-muted">
                {at.connected
                  ? `${t(lang, "Khóa kết thúc bằng", "Key ending in")} ${at.key_last4}. ${at.campaigns.length
                    ? `${t(lang, "Chiến dịch đã được duyệt", "Approved campaigns")}: ${at.campaigns.map((c) => c.name).join(", ")}.`
                    : t(lang, "Chưa có chiến dịch nào duyệt bạn. Hãy đăng ký chiến dịch trên Accesstrade.", "No campaign has approved you yet. Apply on Accesstrade.")}`
                  : t(lang, "Dán khóa API một lần. NARNA tự tạo link cho từng bài và đọc hoa hồng.", "Paste the API key once. NARNA creates a link per post and reads commission.")}
              </p>
            </div>
            {at.connected && canAdmin && <button type="button" className="btn btn-secondary" disabled={action.busy} onClick={disconnect}>{t(lang, "Ngắt nối", "Disconnect")}</button>}
          </div>
          {!at.connected && canAdmin && (
            <form className="af-line" onSubmit={save}>
              <input type="password" autoComplete="off" required minLength={16} aria-label={t(lang, "Khóa API Accesstrade", "Accesstrade API key")} placeholder={t(lang, "Khóa API Accesstrade", "Accesstrade API key")} value={key} onChange={(e) => setKey(e.target.value)} />
              <button type="submit" className="btn btn-primary" disabled={action.busy}>{action.busy ? t(lang, "Đang thử khóa…", "Checking…") : t(lang, "Nối", "Connect")}</button>
            </form>
          )}
          <div className="af-row">
            <div>
              <strong>Shopee Affiliate</strong>
              <p className="shop-muted">
                {t(lang, "Tải báo cáo hoa hồng dạng CSV từ Shopee rồi đưa lên đây. Đưa lại cùng file không bị tính hai lần.", "Export the commission report from Shopee as CSV and upload it. The same file is never counted twice.")}
                {data.shopee_report.last_import_at && ` ${t(lang, "Lần cuối", "Last upload")} ${fmtTime(data.shopee_report.last_import_at, lang)}.`}
              </p>
            </div>
            <label className="btn btn-secondary af-file">
              {t(lang, "Chọn file báo cáo", "Choose a report")}
              <input type="file" className="shop-sr" accept=".csv,text/csv" disabled={action.busy} onChange={(e) => { upload(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          </div>
          <div className="af-row">
            <div>
              <strong>TikTok Shop</strong>
              <p className="shop-muted">{t(lang, "Dùng qua Accesstrade. Nối thẳng cần TikTok duyệt ứng dụng NARNA trước.", "Works through Accesstrade. A direct connection needs TikTok's approval first.")}</p>
            </div>
          </div>
        </div>
      </section>
      <section>
        <h2>{t(lang, "Nơi đăng bài", "Where posts go")}</h2>
        <div className="af-list">
          <div className="af-row">
            <div>
              <strong>Facebook Page</strong> {data.facebook_page && <Badge tone="ok">{data.facebook_page}</Badge>}
              <p className="shop-muted">{data.facebook_page ? t(lang, "Tự đăng sau khi bạn duyệt.", "Posts by itself after you approve.") : t(lang, "Nối Page để tự đăng. Chưa nối thì bạn sao chép bài và tự đăng.", "Connect a Page to post automatically. Until then, copy and post by hand.")}</p>
            </div>
            {!data.facebook_page && <button type="button" className="btn btn-secondary" onClick={() => goto("channels")}>{t(lang, "Nối Page", "Connect a Page")}</button>}
          </div>
          <div className="af-row">
            <div><strong>Threads</strong><p className="shop-muted">{t(lang, "Bạn sao chép bài để đăng. Sẽ tự đăng khi Meta duyệt ứng dụng NARNA.", "Copy and post by hand until Meta approves the NARNA app.")}</p></div>
          </div>
          <div className="af-row">
            <div><strong>TikTok</strong><p className="shop-muted">{t(lang, "NARNA viết kịch bản và chú thích. Bạn quay và tự đăng video.", "NARNA writes the script and caption. You film and post the video.")}</p></div>
          </div>
        </div>
      </section>
    </>
  );
}

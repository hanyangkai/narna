import { useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, t, useAsync, type Lang } from "./ui";

type Row = {
  id: number;
  title: string;
  status: string;
  post: { id: number; message: string; status: string; error: string } | null;
};

/** Posts written for the shop, one by one: read, correct, approve, then publish. */
export function DraftApprovals({ shop, lang, canAdmin }: { shop: ShopSummary; lang: Lang; canAdmin: boolean }) {
  const base = `/shops/${shop.id}`;
  const list = useAsync(() => api<{ approvals: Row[] }>(`${base}/approvals`), [base]);
  const [edits, setEdits] = useState<Record<number, string>>({});
  const [when, setWhen] = useState<Record<number, string>>({});
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const open = (list.data?.approvals ?? []).filter(
    (row) => row.post && ["draft", "failed"].includes(row.post.status) && row.status !== "rejected",
  );
  if (!open.length && !message && !list.error) return null;

  const run = async (fn: () => Promise<unknown>, done: string) => {
    setBusy(true);
    setMessage(null);
    try {
      await fn();
      setMessage({ kind: "ok", text: done });
    } catch (e) {
      setMessage({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
      list.reload();
    }
  };
  const decide = (row: Row, status: "approved" | "rejected") =>
    api(`${base}/approvals/${row.id}/decide`, { method: "POST", json: { status } });
  const approve = async (row: Row, post: NonNullable<Row["post"]>) => {
    const text = edits[post.id];
    if (text !== undefined && text !== post.message) await api(`${base}/posts/${post.id}`, { method: "PATCH", json: { message: text } });
    await decide(row, "approved");
  };

  return (
    <Card title={t(lang, "Bài viết chờ duyệt", "Posts to approve")}>
      <p className="shop-muted">{t(lang, "Đọc lại và sửa từng bài. Bài chỉ lên Page khi bạn bấm đăng hoặc hẹn giờ.", "Read and correct each post. It reaches the Page only when you publish or schedule it.")}</p>
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {message && <Notice kind={message.kind} onClose={() => setMessage(null)}>{message.text}</Notice>}
      <ul className="shop-posts">
        {open.map((row) => {
          const post = row.post!;
          const approved = row.status === "approved";
          return (
            <li key={row.id} className="shop-post">
              <div className="shop-post-top">
                <strong>{row.title}</strong>
                <Badge tone={approved ? "ok" : "warn"}>{approved ? t(lang, "Đã duyệt, chưa đăng", "Approved, not published") : t(lang, "Chờ duyệt", "To approve")}</Badge>
              </div>
              {approved
                ? <p className="shop-pre">{post.message}</p>
                : <textarea rows={8} style={{ width: "100%" }} aria-label={`${t(lang, "Nội dung bài", "Post text")}: ${row.title}`} readOnly={!canAdmin} value={edits[post.id] ?? post.message} onChange={(e) => setEdits({ ...edits, [post.id]: e.target.value })} />}
              {post.error && <p className="shop-err-text">{post.error}</p>}
              {canAdmin && (
                <div className="shop-post-actions">
                  {approved ? (
                    <>
                      <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(() => api(`${base}/posts/${post.id}/publish`, { method: "POST" }), t(lang, "Đã đăng lên Page", "Published to the Page"))}>{t(lang, "Đăng ngay", "Publish now")}</button>
                      <input type="datetime-local" aria-label={t(lang, "Giờ đăng", "Publish time")} value={when[post.id] ?? ""} onChange={(e) => setWhen({ ...when, [post.id]: e.target.value })} />
                      <button type="button" className="btn btn-secondary" disabled={busy || !when[post.id]} onClick={() => run(() => api(`${base}/posts/${post.id}/schedule`, { method: "POST", json: { scheduled_at: new Date(when[post.id]).toISOString() } }), t(lang, "Đã hẹn giờ đăng", "Scheduled"))}>{t(lang, "Hẹn giờ", "Schedule")}</button>
                    </>
                  ) : (
                    <button type="button" className="btn btn-primary" disabled={busy} onClick={() => run(() => approve(row, post), t(lang, "Đã duyệt bài", "Post approved"))}>{t(lang, "Duyệt bài này", "Approve this post")}</button>
                  )}
                  <button type="button" className="btn btn-ghost" disabled={busy} onClick={() => run(() => decide(row, "rejected"), t(lang, "Đã bỏ bài khỏi danh sách", "Post removed from the list"))}>{t(lang, "Bỏ bài này", "Discard")}</button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
      {!canAdmin && <p className="shop-muted">{t(lang, "Chủ shop hoặc quản trị viên sẽ duyệt bài.", "An owner or admin approves posts.")}</p>}
    </Card>
  );
}

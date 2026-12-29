import { useState } from "react";
import { Check, useAct } from "./CareTab";
import { api, fmtTime, type ShopSummary } from "./shopApi";
import { Badge, Card, Notice, useAsync, type Lang } from "./ui";

type Status = "lead" | "waiting_customer" | "converted" | "needs_human";
type Settings = { hide_phone_comments: boolean; order_public_reply: boolean };
type CommentOrder = {
  id: number; link: string; page_name: string; customer_name: string; message: string; items: { name: string; qty: number }[];
  notes: string; phone: string; status: Status; reason: string; order_id: number | null; is_live: boolean; hidden: boolean; created_at: string;
};
type Answer = { comment_orders: CommentOrder[]; counts: Record<Status, number>; pages: { id: number; name: string; settings: Settings }[] };

const STATUS: Record<Status, { vi: string; en: string; tone: "info" | "warn" | "ok" | "bad" }> = {
  lead: { vi: "Mới ghi nhận", en: "Lead", tone: "info" },
  waiting_customer: { vi: "Chờ khách trả lời", en: "Waiting for customer", tone: "warn" },
  needs_human: { vi: "Cần người xử lý", en: "Needs a person", tone: "bad" },
  converted: { vi: "Đã thành đơn", en: "Converted", tone: "ok" },
};
const REASON: Record<string, [string, string]> = {
  private_reply_failed: ["Facebook không gửi được tin riêng", "Facebook did not deliver the private reply"],
  comment_gone: ["Bình luận không còn tồn tại", "The comment no longer exists"],
  no_contact: ["Khách không muốn nhận tin", "Customer asked not to be messaged"],
  quota_exhausted: ["Hết tin nhắn AI", "Out of AI messages"],
  rate_limit: ["Khách bình luận nhiều, không nhắn thêm", "Many comments, not messaged again"],
  human_requested: ["Khách muốn gặp nhân viên", "Customer asked for a person"],
};

export default function CommentOrdersCard({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const s = (vi: string, en: string) => (lang === "en" ? en : vi);
  const [status, setStatus] = useState<Status | "">("");
  const list = useAsync(() => api<Answer>(`/shops/${shop.id}/comments/orders${status ? `?status=${status}` : ""}`), [shop.id, status]);
  const { act, busy, notice } = useAct();
  const save = (page: number, change: Partial<Settings>) =>
    !busy && void act(() => api(`/shops/${shop.id}/pages/${page}/comment-settings`, { method: "PATCH", json: change }), s("Đã lưu.", "Saved.")).then((ok) => { if (ok) list.reload(); });
  const data = list.data;
  if (data && data.pages.length === 0 && data.comment_orders.length === 0 && !status) return null;

  return (
    <Card
      title={s("Đơn từ bình luận Facebook", "Orders from Facebook comments")}
      actions={
        <select aria-label={s("Lọc trạng thái đơn từ bình luận", "Filter comment orders by status")} value={status} onChange={(e) => setStatus(e.target.value as Status | "")}>
          <option value="">{s("Tất cả", "All")}</option>
          {(Object.keys(STATUS) as Status[]).map((k) => <option key={k} value={k}>{STATUS[k][lang]}{data ? ` (${data.counts[k]})` : ""}</option>)}
        </select>
      }
    >
      {notice}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {data?.pages.map((p) => (
        <div key={p.id} role="group" aria-label={p.name}>
          <strong>{p.name}</strong>
          <Check on={p.settings.hide_phone_comments} set={(v) => save(p.id, { hide_phone_comments: v })}>
            {s("Ẩn bình luận có số điện thoại (số vẫn được lưu vào hồ sơ khách)", "Hide comments with a phone number (the number is still saved)")}
          </Check>
          <Check on={p.settings.order_public_reply} set={(v) => save(p.id, { order_public_reply: v })}>
            {s("Trả lời công khai dưới bình luận đặt hàng", "Also reply in public under order comments")}
          </Check>
        </div>
      ))}
      {data && data.comment_orders.length === 0 && (
        <p className="shop-muted">{s("Chưa có đơn nào. Khi khách bình luận \"chốt 2 cái\" hoặc để lại số điện thoại, đơn sẽ hiện ở đây.", "Nothing yet. When someone comments an order or a phone number, it shows here.")}</p>
      )}
      {data && data.comment_orders.length > 0 && (
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead>
              <tr>
                <th>{s("Khách hàng", "Customer")}</th>
                <th>{s("Bình luận", "Comment")}</th>
                <th>{s("Sản phẩm", "Items")}</th>
                <th>{s("Trạng thái", "Status")}</th>
                <th>{s("Thời gian", "Time")}</th>
              </tr>
            </thead>
            <tbody>
              {data.comment_orders.map((o) => (
                <tr key={o.id}>
                  <td>
                    <strong>{o.customer_name || s("(chưa có tên)", "(no name)")}</strong>
                    <div className="shop-muted">{o.phone || s("(chưa có số)", "(no phone)")}</div>
                  </td>
                  <td>
                    <div style={{ whiteSpace: "pre-line" }}>{o.message}</div>
                    {o.is_live && <Badge tone="info">Live</Badge>} {o.hidden && <Badge>{s("Đã ẩn", "Hidden")}</Badge>}
                    <div className="shop-muted">
                      {o.page_name} {o.link && <a href={o.link} target="_blank" rel="noreferrer">{s("Mở bình luận", "Open comment")}</a>}
                    </div>
                  </td>
                  <td>
                    {o.items.map((i) => <div key={i.name}>{i.qty} × {i.name}</div>)}
                    {o.notes && <div className="shop-muted">{o.notes}</div>}
                    {!o.items.length && !o.notes && <span className="shop-muted">{s("(chưa rõ)", "(not clear yet)")}</span>}
                  </td>
                  <td>
                    <Badge tone={STATUS[o.status].tone}>{STATUS[o.status][lang]}</Badge>
                    {o.order_id && <div className="shop-muted">{s("Đơn", "Order")} #{o.order_id}</div>}
                    {REASON[o.reason] && <div className="shop-muted">{s(...REASON[o.reason])}</div>}
                  </td>
                  <td>{fmtTime(o.created_at, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

import { useState } from "react";
import CommentOrdersCard from "./CommentOrdersCard";
import { api, downloadOrdersCsv, fmtTime, formatMoney, type ShopSummary } from "./shopApi";
import OrderShipping, { useShipments } from "./shipping/OrderShipping";
import { Badge, Card, ChannelBadge, ChannelFilter, errMsg, Notice, useAsync } from "./ui";

type Order = {
  id: number;
  customer_name: string;
  phone: string;
  address: string;
  items: { name: string; qty: number; unit_price: number | null }[];
  total_amount: number;
  discount_amount?: number;
  voucher_code?: string;
  notes: string;
  source: string;
  channel: string;
  status: string;
  created_at: string;
};

export const ORDER_STATUS: Record<string, { label: string; tone: "info" | "warn" | "ok" | "bad" | "muted" }> = {
  new: { label: "Mới", tone: "info" },
  confirmed: { label: "Đã xác nhận", tone: "warn" },
  shipping: { label: "Đang giao", tone: "warn" },
  completed: { label: "Hoàn thành", tone: "ok" },
  canceled: { label: "Đã hủy", tone: "bad" },
};

export default function OrdersTab({ shop, lang = "en" }: { shop: ShopSummary; lang?: "vi" | "en" }) {
  const en = lang === "en";
  const statusLabel = (key: string) => {
    const labels: Record<string, string> = en
      ? { new: "New", confirmed: "Confirmed", shipping: "Shipping", completed: "Completed", canceled: "Canceled" }
      : { new: "Mới", confirmed: "Đã xác nhận", shipping: "Đang giao", completed: "Hoàn thành", canceled: "Đã hủy" };
    return labels[key] || key;
  };
  const [filter, setFilter] = useState("");
  const [channel, setChannel] = useState("");
  const [error, setError] = useState<string | null>(null);
  const orderQuery = new URLSearchParams({ ...(filter ? { status: filter } : {}), ...(channel ? { channel } : {}) }).toString();
  const orders = useAsync(
    () => api<{ orders: Order[] }>(`/shops/${shop.id}/orders${orderQuery ? `?${orderQuery}` : ""}`),
    [shop.id, orderQuery],
  );

  const shipments = useShipments(shop.id);

  const setStatus = async (id: number, status: string) => {
    try {
      await api(`/shops/${shop.id}/orders/${id}`, { method: "PATCH", json: { status } });
      orders.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
    <Card
      title={en ? "Orders" : "Đơn hàng"}
      actions={
        <>
          <ChannelFilter value={channel} onChange={setChannel} label={en ? "Filter orders by channel" : "Lọc đơn theo kênh"} allLabel={en ? "All channels" : "Tất cả kênh"} only={["facebook", "instagram", "zalo"]} />
          <select aria-label={en ? "Filter by status" : "Lọc trạng thái"} value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">{en ? "All" : "Tất cả"}</option>
            {Object.keys(ORDER_STATUS).map((k) => (
              <option key={k} value={k}>
                {statusLabel(k)}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-secondary" onClick={() => downloadOrdersCsv(shop.id).catch((e) => setError(errMsg(e)))}>
            {en ? "Export CSV" : "Xuất CSV"}
          </button>
        </>
      }
    >
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {orders.error && <Notice kind="error">{orders.error}</Notice>}
      {orders.data && orders.data.orders.length === 0 && <p className="shop-muted">{en ? "No orders yet. Orders appear here after a customer confirms on Messenger, Instagram, or Zalo." : "Chưa có đơn hàng nào. Khi khách chốt đơn qua Messenger, Instagram hoặc Zalo, đơn sẽ hiện ở đây."}</p>}
      <div className="shop-table-wrap">
        {orders.data && orders.data.orders.length > 0 && (
          <table className="shop-table">
            <thead>
              <tr>
                <th>#</th>
                <th>{en ? "Channel" : "Kênh"}</th>
                <th>{en ? "Customer" : "Khách hàng"}</th>
                <th>{en ? "Items" : "Sản phẩm"}</th>
                <th>{en ? "Total" : "Tổng"}</th>
                <th>{en ? "Time" : "Thời gian"}</th>
                <th>{en ? "Status" : "Trạng thái"}</th>
                <th>{en ? "Shipping" : "Vận chuyển"}</th>
              </tr>
            </thead>
            <tbody>
              {orders.data.orders.map((o) => (
                <tr key={o.id}>
                  <td>{o.id}</td>
                  <td><ChannelBadge platform={o.channel} /></td>
                  <td>
                    <strong>{o.customer_name || (en ? "(no name)" : "(chưa có tên)")}</strong> {o.source === "playground" && <Badge tone="muted">{en ? "Bot test" : "Thử bot"}</Badge>}
                    <div className="shop-muted">{o.phone}</div>
                    <div className="shop-muted">{o.address || (en ? "(no address)" : "(chưa có địa chỉ)")}</div>
                  </td>
                  <td>
                    {o.items.map((i, k) => (
                      <div key={k}>
                        {i.qty} × {i.name}
                      </div>
                    ))}
                    {o.notes && <div className="shop-muted">{o.notes}</div>}
                  </td>
                  <td>
                    {formatMoney(o.total_amount, shop.currency || "VND", lang)}
                    {o.voucher_code && <div className="shop-muted">{o.voucher_code}{o.discount_amount ? ` −${formatMoney(o.discount_amount, shop.currency || "VND", lang)}` : ""}</div>}
                  </td>
                  <td>{fmtTime(o.created_at, lang)}</td>
                  <td>
                    <Badge tone={ORDER_STATUS[o.status]?.tone ?? "muted"}>{statusLabel(o.status)}</Badge>
                    <select aria-label={en ? `Order ${o.id} status` : `Trạng thái đơn ${o.id}`} value={o.status} onChange={(e) => setStatus(o.id, e.target.value)}>
                      {Object.keys(ORDER_STATUS).map((k) => (
                        <option key={k} value={k}>
                          {statusLabel(k)}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <OrderShipping
                      shop={shop}
                      order={o}
                      shipment={shipments.byOrder.get(o.id)}
                      lang={lang}
                      onChanged={() => {
                        shipments.reload();
                        orders.reload();
                      }}
                    />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </Card>
    <CommentOrdersCard shop={shop} lang={lang} />
    </div>
  );
}

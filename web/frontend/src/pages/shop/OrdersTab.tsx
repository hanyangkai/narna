import { useState } from "react";
import { api, downloadOrdersCsv, fmtTime, vnd, type ShopSummary } from "./shopApi";
import OrderShipping, { useShipments } from "./shipping/OrderShipping";
import { Badge, Card, ChannelBadge, ChannelFilter, errMsg, Notice, useAsync } from "./ui";

type Order = {
  id: number;
  customer_name: string;
  phone: string;
  address: string;
  items: { name: string; qty: number; unit_price: number | null }[];
  total_amount: number;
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

export default function OrdersTab({ shop }: { shop: ShopSummary }) {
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
    <Card
      title="Đơn hàng"
      actions={
        <>
          <ChannelFilter value={channel} onChange={setChannel} label="Lọc đơn theo kênh" only={["facebook", "instagram", "zalo"]} />
          <select aria-label="Lọc trạng thái" value={filter} onChange={(e) => setFilter(e.target.value)}>
            <option value="">Tất cả</option>
            {Object.entries(ORDER_STATUS).map(([k, v]) => (
              <option key={k} value={k}>
                {v.label}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-secondary" onClick={() => downloadOrdersCsv(shop.id).catch((e) => setError(errMsg(e)))}>
            Xuất CSV
          </button>
        </>
      }
    >
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      {orders.error && <Notice kind="error">{orders.error}</Notice>}
      {orders.data && orders.data.orders.length === 0 && <p className="shop-muted">Chưa có đơn hàng nào. Khi khách chốt đơn qua Messenger, Instagram hoặc Zalo, đơn sẽ hiện ở đây.</p>}
      <div className="shop-table-wrap">
        {orders.data && orders.data.orders.length > 0 && (
          <table className="shop-table">
            <thead>
              <tr>
                <th>#</th>
                <th>Kênh</th>
                <th>Khách hàng</th>
                <th>Sản phẩm</th>
                <th>Tổng</th>
                <th>Thời gian</th>
                <th>Trạng thái</th>
                <th>Vận chuyển</th>
              </tr>
            </thead>
            <tbody>
              {orders.data.orders.map((o) => (
                <tr key={o.id}>
                  <td>{o.id}</td>
                  <td><ChannelBadge platform={o.channel} /></td>
                  <td>
                    <strong>{o.customer_name || "(chưa có tên)"}</strong> {o.source === "playground" && <Badge tone="muted">Thử bot</Badge>}
                    <div className="shop-muted">{o.phone}</div>
                    <div className="shop-muted">{o.address || "(chưa có địa chỉ)"}</div>
                  </td>
                  <td>
                    {o.items.map((i, k) => (
                      <div key={k}>
                        {i.qty} × {i.name}
                      </div>
                    ))}
                    {o.notes && <div className="shop-muted">{o.notes}</div>}
                  </td>
                  <td>{vnd(o.total_amount)}</td>
                  <td>{fmtTime(o.created_at)}</td>
                  <td>
                    <Badge tone={ORDER_STATUS[o.status]?.tone ?? "muted"}>{ORDER_STATUS[o.status]?.label ?? o.status}</Badge>
                    <select aria-label={`Trạng thái đơn ${o.id}`} value={o.status} onChange={(e) => setStatus(o.id, e.target.value)}>
                      {Object.entries(ORDER_STATUS).map(([k, v]) => (
                        <option key={k} value={k}>
                          {v.label}
                        </option>
                      ))}
                    </select>
                  </td>
                  <td>
                    <OrderShipping
                      shop={shop}
                      order={o}
                      shipment={shipments.byOrder.get(o.id)}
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
  );
}

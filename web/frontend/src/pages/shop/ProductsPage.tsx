import { api, vnd, type Knowledge, type ShopSummary } from "./shopApi";
import { Card, useAsync } from "./ui";

export default function ProductsPage({ shop, goto }: { shop: ShopSummary; goto: (tab: string) => void }) {
  const data = useAsync(() => api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`), [shop.id]);
  const products = data.data?.knowledge.products ?? [];

  return (
    <div className="shop-stack">
      <Card
        title="Sản phẩm"
        actions={
          <button type="button" className="btn btn-primary" onClick={() => goto("knowledge")}>
            {products.length === 0 ? "Thêm sản phẩm" : "Sửa trong Kiến thức"}
          </button>
        }
      >
        <p className="shop-muted">
          Danh mục lấy từ kiến thức shop — nguồn giá mà bot và đơn hàng đang dùng. Chưa có bảng SKU riêng.
        </p>
        {data.error && <p className="shop-err-text">{data.error}</p>}
        {data.loading && !data.data && <p className="shop-muted">Đang tải…</p>}
        {data.data && products.length === 0 && <p className="shop-muted">Chưa có sản phẩm. Thêm trong Kiến thức shop để bot báo giá.</p>}
        {products.length > 0 && (
          <div className="shop-table-wrap">
            <table className="shop-table">
              <thead>
                <tr>
                  <th>Tên</th>
                  <th>Giá</th>
                  <th>Giá cũ</th>
                  <th>Đơn vị</th>
                  <th>Tồn</th>
                  <th>Ghi chú</th>
                </tr>
              </thead>
              <tbody>
                {products.map((p, i) => (
                  <tr key={`${p.name}-${i}`}>
                    <td>{p.name || "—"}</td>
                    <td>{vnd(p.price)}</td>
                    <td>{vnd(p.old_price)}</td>
                    <td>{p.unit || "—"}</td>
                    <td>{p.stock === null || p.stock === undefined ? "—" : String(p.stock)}</td>
                    <td>{p.note || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

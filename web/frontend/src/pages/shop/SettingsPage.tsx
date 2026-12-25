import BillingTab from "./BillingTab";
import type { Overview, ShopSummary } from "./shopApi";
import { Badge, Card } from "./ui";

export default function SettingsPage({
  shop,
  overview,
  reloadOverview,
}: {
  shop: ShopSummary;
  overview: Overview;
  reloadOverview: () => void;
}) {
  return (
    <div className="shop-stack">
      <Card title="Workspace">
        <ul className="shop-list">
          <li>
            <span>Shop</span>
            <strong>{shop.name}</strong>
          </li>
          <li>
            <span>Gói</span>
            <span>
              {overview.plan.name} <Badge tone="info">{shop.effective_plan}</Badge>
            </span>
          </li>
          <li>
            <span>Chế độ</span>
            <Badge tone={overview.mode === "live" ? "ok" : "info"}>{overview.mode === "live" ? "Hoạt động thật" : "Thử nghiệm"}</Badge>
          </li>
          <li>
            <span>Page đã kết nối</span>
            <span>{overview.pages.filter((p) => p.status === "connected").length}</span>
          </li>
        </ul>
        <p className="shop-muted">
          Thành viên, phân quyền và chính sách bảo mật nhiều người chưa có trong mô hình tổ chức. Mỗi tài khoản hiện là một chủ shop với API key.
        </p>
      </Card>
      <BillingTab shop={shop} overview={overview} reloadOverview={reloadOverview} />
    </div>
  );
}

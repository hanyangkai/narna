import { useT, useLang } from "../../i18n";
import { api, type Overview, type ShopSummary } from "./shopApi";
import { Num } from "../../components/fx/Num";
import { SetupNudge } from "./SetupCard";
import { Card, useAsync } from "./ui";

type Post = { id: number; status: string };

export default function SocialHome({
  shop,
  overview,
  goto,
}: {
  shop: ShopSummary;
  overview: Overview;
  goto: (tab: string) => void;
}) {
  const t = useT();
  const { lang } = useLang();
  const posts = useAsync(() => api<{ posts: Post[] }>(`/shops/${shop.id}/posts`), [shop.id]);
  const scheduled = (posts.data?.posts || []).filter((post) => post.status === "scheduled").length;
  const n = (value: number) => <Num value={value} lang={lang === "en" ? "en" : "vi"} />;

  return (
    <div className="shop-social-home">
      <p className="shop-muted">{t("social.homeLead")}</p>
      <SetupNudge shop={shop} lang={lang === "en" ? "en" : "vi"} goto={goto} />
      <div className="shop-grid">
        <Card title={t("social.ordersToday")}>
          <div className="shop-stat">{n(overview.today_orders)}</div>
          <p className="shop-muted">{n(overview.new_orders)} {t("social.newOrders")}</p>
          <button type="button" className="shop-link" onClick={() => goto("sc-orders")}>{t("social.openOrders")}</button>
        </Card>
        <Card title={t("social.pendingInbox")}>
          <div className={`shop-stat ${overview.needs_human ? "shop-stat-alert" : ""}`}>{n(overview.needs_human)}</div>
          <p className="shop-muted">{t("social.pendingInboxLead")}</p>
          <button type="button" className="shop-link" onClick={() => goto("sc-inbox")}>{t("social.openInbox")}</button>
        </Card>
        <Card title={t("social.scheduledPosts")}>
          <div className="shop-stat">{posts.loading && !posts.data ? "—" : n(scheduled)}</div>
          <p className="shop-muted">{t("social.scheduledLead")}</p>
          <button type="button" className="shop-link" onClick={() => goto("sc-calendar")}>{t("social.openContent")}</button>
        </Card>
        <Card title={t("social.aiLeft")}>
          <div className={`shop-stat ${overview.quota.exhausted ? "shop-stat-alert" : ""}`}>{n(overview.quota.remaining)}</div>
          <p className="shop-muted">{overview.quota.exhausted ? t("social.aiStopped") : t("social.aiLeftLead")}</p>
          <button type="button" className="shop-link" onClick={() => goto("billing")}>{t("social.topup")}</button>
        </Card>
      </div>
    </div>
  );
}

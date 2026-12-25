import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { NAV, type NavItem } from "../../lib/nav";
import { useLang } from "../../i18n";

/**
 * Bottom menu for phones (shown only under 900px by app.css). Same five items as the sidebar,
 * read from NAV, so web, iOS and Android keep one menu. Hidden while typing so the keyboard has room.
 */
export function MobileNav(props: {
  active: NavItem["id"];
  waiting: number;
  signedIn: boolean;
  hideCompanyAgent?: boolean;
  icon: (name: NavItem["icon"]) => ReactNode;
  onLocked: () => void;
  onNavigate?: () => void;
}) {
  const { t } = useLang();
  const items = NAV.filter((item) => !props.hideCompanyAgent || item.id === "sales" || item.id === "settings");
  return (
    <nav className="app-mobile-nav" aria-label={t("nav.workspace")}>
      {items.map((item) => {
        const active = props.active === item.id;
        const count = item.id === "work" ? props.waiting : 0;
        return (
          <Link
            key={item.id}
            to={item.path}
            className={active ? "active" : undefined}
            aria-current={active ? "page" : undefined}
            aria-label={count > 0 ? `${t(item.label)}, ${count} ${t("nav.waiting")}` : t(item.label)}
            onClick={(event) => {
              if (!props.signedIn && !item.guest) {
                event.preventDefault();
                props.onLocked();
                return;
              }
              props.onNavigate?.();
            }}
          >
            <span className="app-mobile-nav-icon">
              {props.icon(item.icon)}
              {count > 0 ? <span className="app-mobile-nav-count">{count > 99 ? "99+" : count}</span> : null}
            </span>
            <span className="app-mobile-nav-label">{t(item.label)}</span>
          </Link>
        );
      })}
    </nav>
  );
}

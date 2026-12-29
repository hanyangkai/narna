import { motion } from "motion/react";
import { Link } from "react-router-dom";
import { SPRING } from "../../components/fx/easing";
import { NavIcon } from "../../components/fx/NavIcon";
import { Num } from "../../components/fx/Num";
import { NAV, type NavItem } from "../../lib/nav";
import { useLang } from "../../i18n";

const NavLink = motion.create(Link);

/**
 * Bottom menu for phones (shown only under 900px by app.css). Same five items as the sidebar,
 * read from NAV, so web, iOS and Android keep one menu. Hidden while typing so the keyboard has room.
 */
export function MobileNav(props: {
  active: NavItem["id"];
  waiting: number;
  signedIn: boolean;
  onLocked: () => void;
  onNavigate?: () => void;
}) {
  const { t } = useLang();
  return (
    <nav className="app-mobile-nav" aria-label={t("nav.workspace")}>
      {NAV.map((item) => {
        const active = props.active === item.id;
        const count = item.id === "work" ? props.waiting : 0;
        return (
          <NavLink
            key={item.id}
            to={item.path}
            initial="rest"
            animate="rest"
            whileTap="play"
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
              {active ? <motion.span layoutId="app-mobile-pill" className="app-mobile-nav-pill" transition={SPRING} /> : null}
              <NavIcon name={item.icon} />
              {count > 0 ? <span className="app-mobile-nav-count">{count > 99 ? "99+" : <Num value={count} />}</span> : null}
            </span>
            <span className="app-mobile-nav-label">{t(item.label)}</span>
          </NavLink>
        );
      })}
    </nav>
  );
}

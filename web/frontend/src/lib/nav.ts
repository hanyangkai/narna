import type { TranslationKey } from "../i18n/en";

export type NavItem = {
  id: "chat" | "work" | "team" | "sales" | "settings";
  path: string;
  label: TranslationKey;
  icon: "chat" | "runs" | "agents" | "shop" | "settings";
  /** Guests can open it without an account. */
  guest?: boolean;
  /** pages are close relatives that share one tab, the first of them being the tab itself. */
  tabs: Array<{ path: string; label: TranslationKey; pages?: Array<{ path: string; label: TranslationKey }> }>;
};

/** The whole menu. Every page that used to be a menu item is a tab here, at its old address. */
export const NAV: NavItem[] = [
  { id: "chat", path: "/", label: "nav.chat", icon: "chat", guest: true, tabs: [] },
  {
    id: "work",
    path: "/runs",
    label: "nav.work",
    icon: "runs",
    tabs: [
      { path: "/runs", label: "nav.tabProgress" },
      { path: "/spaces", label: "nav.spaces" },
      { path: "/workflows", label: "nav.workflows" },
      { path: "/documents", label: "nav.documents", pages: [{ path: "/documents", label: "nav.docsOnly" }, { path: "/boards", label: "nav.boards" }] },
      { path: "/projects", label: "nav.tabPlans", pages: [{ path: "/projects", label: "nav.projects" }, { path: "/desk", label: "nav.goals" }] },
    ],
  },
  {
    id: "team",
    path: "/agents",
    label: "nav.team",
    icon: "agents",
    tabs: [
      { path: "/agents", label: "nav.workforce" },
      { path: "/companies", label: "nav.companies" },
      { path: "/network", label: "nav.network" },
    ],
  },
  { id: "sales", path: "/social-business", label: "nav.social", icon: "shop", tabs: [
    { path: "/social-business", label: "nav.social" },
    { path: "/money", label: "nav.money" },
  ] },
  {
    id: "settings",
    path: "/settings",
    label: "nav.settings",
    icon: "settings",
    guest: true,
    tabs: [
      { path: "/settings", label: "nav.tabAccount", pages: [{ path: "/settings", label: "nav.tabAccount" }, { path: "/billing", label: "nav.usageBilling" }] },
      { path: "/connections", label: "nav.connections" },
      { path: "/knowledge", label: "nav.knowledge" },
      { path: "/memory", label: "nav.memory" },
      { path: "/notifications", label: "nav.notifications" },
      { path: "/learn", label: "nav.learn" },
    ],
  },
];

const ALIASES: Record<string, string> = { "/integrations": "/connections", "/admin/integrations": "/connections" };

function clean(pathname: string): string {
  const path = pathname.replace(/^\/app(?=\/|$)/, "").replace(/\/+$/, "") || "/";
  return ALIASES[path] || path;
}

const under = (path: string, base: string) => path === base || path.startsWith(`${base}/`);

/** The menu item that owns a page. Unknown pages belong to Chat. */
export function navItemFor(pathname: string): NavItem {
  const path = clean(pathname);
  return NAV.find((item) => item.id !== "chat" && [item.path, ...item.tabs.flatMap((tab) => [tab.path, ...(tab.pages || []).map((page) => page.path)])].some((base) => under(path, base))) || NAV[0];
}

/** The open tab, or null inside a detail page that has its own tabs. */
export function navTabFor(pathname: string): string | null {
  const path = clean(pathname);
  const tab = navItemFor(pathname).tabs.find((row) => under(path, row.path) || row.pages?.some((page) => under(path, page.path)));
  if (!tab) return null;
  if (tab.pages?.some((page) => page.path === path)) return tab.path;
  return path === tab.path || tab.path === "/connections" ? tab.path : null;
}

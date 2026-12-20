import { Link, useLocation } from "react-router-dom";

const GROUPS = [
  {
    label: "Company",
    links: [
      { to: "/companies", label: "Discover" },
      { to: "/companies/mine", label: "My companies" },
      { to: "/companies/build", label: "Build company" },
      { to: "/company", label: "Command Center", exact: true },
      { to: "/company/org", label: "Organization" },
    ],
  },
  {
    label: "Workforce",
    links: [
      { to: "/company/ceo", label: "AI CEO" },
      { to: "/studio", label: "Agents" },
    ],
  },
  {
    label: "Execution",
    links: [
      { to: "/work", label: "Tasks" },
      { to: "/studio", label: "Workflows" },
      { to: "/govern", label: "Approvals" },
    ],
  },
  {
    label: "Workspace",
    links: [
      { to: "/ask", label: "Giao việc" },
      { to: "/work", label: "Kinh doanh" },
      { to: "/shop", label: "Shop" },
    ],
  },
] as const;

function isActive(pathname: string, to: string, exact?: boolean) {
  if (exact) return pathname === to;
  if (to === "/companies") return pathname === "/companies" || /^\/companies\/(?!mine$|build$)/.test(pathname);
  return pathname === to || pathname.startsWith(`${to}/`);
}

export default function CompanyAppShell({ children }: { children: React.ReactNode }) {
  const { pathname, search } = useLocation();
  const companyId = new URLSearchParams(search).get("id");
  const withCompany = (to: string) =>
    companyId && to.startsWith("/company") ? `${to}?id=${encodeURIComponent(companyId)}` : to;

  return (
    <div className="company-app">
      <aside className="company-app-sidebar" aria-label="AI Company app">
        <Link to="/ask" className="company-app-brand">
          NARNA
        </Link>
        <p className="company-app-product">AI Company</p>
        {GROUPS.map((group) => (
          <div key={group.label} className="company-app-group">
            <span>{group.label}</span>
            {group.links.map((link) => (
              <Link
                key={`${group.label}-${link.to}-${link.label}`}
                to={withCompany(link.to)}
                className={isActive(pathname, link.to, "exact" in link && link.exact) ? "active" : ""}
              >
                {link.label}
              </Link>
            ))}
          </div>
        ))}
      </aside>
      <div className="company-app-main">{children}</div>
    </div>
  );
}

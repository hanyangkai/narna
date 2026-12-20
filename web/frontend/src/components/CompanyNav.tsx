import { Link, useLocation } from "react-router-dom";

const GROUPS = [
  {
    label: "Company",
    links: [
      { to: "/companies", label: "Discover" },
      { to: "/companies/mine", label: "My companies" },
      { to: "/company", label: "Command Center", exact: true },
      { to: "/company/org", label: "Organization" },
    ],
  },
  {
    label: "Workforce",
    links: [
      { to: "/company/ceo", label: "AI CEO" },
      { to: "/company/org", label: "Departments" },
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
    label: "Business",
    links: [
      { to: "/shop", label: "Commerce / social" },
      { to: "/work", label: "Workspace" },
      { to: "/ask", label: "Ask" },
    ],
  },
] as const;

function isActive(pathname: string, to: string, exact?: boolean) {
  if (exact) return pathname === to;
  if (to === "/companies") return pathname === "/companies" || /^\/companies\/(?!mine$|build$)/.test(pathname);
  return pathname === to || pathname.startsWith(`${to}/`);
}

export default function CompanyNav() {
  const { pathname, search } = useLocation();
  const companyId = new URLSearchParams(search).get("id");
  const withCompany = (to: string) =>
    companyId && to.startsWith("/company") ? `${to}?id=${encodeURIComponent(companyId)}` : to;
  return (
    <nav className="company-nav" aria-label="AI Company">
      {GROUPS.map((group) => (
        <div key={group.label} className="company-nav-group">
          <span>{group.label}</span>
          <div>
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
        </div>
      ))}
    </nav>
  );
}

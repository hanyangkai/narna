import { useEffect, useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { activateOrganization, listOrganizations } from "../api";

const LEVELS = [
  { to: "/companies", label: "AI Company" },
  { to: "/ask", label: "Giao việc" },
  { to: "/work", label: "Kinh doanh" },
  { to: "/studio", label: "Chuyên nghiệp" },
  { to: "/govern", label: "Doanh nghiệp" },
];

const SECTIONS = [
  { to: "/ask", label: "Chat" },
  { to: "/studio#agents", label: "Agents" },
  { to: "/work#projects", label: "Projects" },
  { to: "/work#tasks", label: "Tasks" },
  { to: "/work#knowledge", label: "Knowledge" },
  { to: "/studio#workflows", label: "Workflows" },
  { to: "/studio#artifacts", label: "Files" },
  { to: "/studio#integrations", label: "Integrations" },
  { to: "/govern#activity", label: "Activity" },
];

const PERSONAS = [
  { id: "personal", label: "Cá nhân", to: "/ask" },
  { id: "founder", label: "Founder", to: "/work" },
  { id: "business", label: "Doanh nghiệp nhỏ", to: "/work" },
  { id: "enterprise", label: "Enterprise", to: "/govern" },
  { id: "developer", label: "Developer", to: "/studio" },
];

const PIN_KEY = "narna_pinned_nav";
const PERSONA_KEY = "narna_persona";

export default function ExperienceNav() {
  const { pathname } = useLocation();
  const [pinned, setPinned] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(PIN_KEY) || "[]") as string[];
    } catch {
      return [];
    }
  });
  const [persona, setPersona] = useState(() => localStorage.getItem(PERSONA_KEY) || "");
  const [sectionsOpen, setSectionsOpen] = useState(() => localStorage.getItem("narna_sections_open") !== "0");
  const [organizations, setOrganizations] = useState<Array<{ orgId: number; name: string; active?: boolean }>>([]);
  const [activeOrgId, setActiveOrgId] = useState<number | "">("");

  useEffect(() => {
    const key = localStorage.getItem("uap_api_key") || undefined;
    void listOrganizations(key)
      .then((data) => {
        setOrganizations(data.organizations || []);
        setActiveOrgId(data.activeOrgId);
      })
      .catch(() => undefined);
  }, [pathname]);

  useEffect(() => {
    localStorage.setItem(PIN_KEY, JSON.stringify(pinned));
  }, [pinned]);

  const togglePin = (to: string) => {
    setPinned((prev) => (prev.includes(to) ? prev.filter((item) => item !== to) : [...prev, to]));
  };

  return (
    <div className="workspace-shell-nav">
      {!persona && (
        <section className="onboarding-card" aria-label="Bắt đầu">
          <strong>Bạn dùng NARNA để làm gì?</strong>
          <div className="experience-nav">
            {PERSONAS.map((item) => (
              <Link
                key={item.id}
                to={item.to}
                onClick={() => {
                  localStorage.setItem(PERSONA_KEY, item.id);
                  setPersona(item.id);
                }}
              >
                {item.label}
              </Link>
            ))}
          </div>
        </section>
      )}
      {organizations.length > 0 && (
        <label className="org-switch">
          Tổ chức
          <select
            aria-label="Chuyển tổ chức"
            value={activeOrgId}
            onChange={(event) => {
              const next = Number(event.target.value);
              const key = localStorage.getItem("uap_api_key") || undefined;
              void activateOrganization(next, key).then(() => {
                setActiveOrgId(next);
                window.location.reload();
              });
            }}
          >
            {organizations.map((item) => (
              <option key={item.orgId} value={item.orgId}>
                {item.name}
              </option>
            ))}
          </select>
        </label>
      )}
      <nav className="experience-nav" aria-label="Không gian làm việc">
        {LEVELS.map((level) => (
          <Link
            key={level.to}
            to={level.to}
            className={
              pathname === level.to ||
              (level.to === "/companies" && (pathname.startsWith("/companies") || pathname.startsWith("/company")))
                ? "active"
                : ""
            }
          >
            {level.label}
          </Link>
        ))}
      </nav>
      <button
        type="button"
        className="btn btn-secondary"
        onClick={() => {
          const next = !sectionsOpen;
          setSectionsOpen(next);
          localStorage.setItem("narna_sections_open", next ? "1" : "0");
        }}
      >
        {sectionsOpen ? "Thu gọn mục" : "Mở mục"}
      </button>
      {sectionsOpen && (
        <nav className="workspace-sidebar" aria-label="Mục làm việc">
          {SECTIONS.map((section) => (
            <span key={section.to} className="workspace-sidebar-item">
              <Link to={section.to}>{section.label}</Link>
              <button type="button" onClick={() => togglePin(section.to)} aria-label={`Ghim ${section.label}`}>
                {pinned.includes(section.to) ? "Đã ghim" : "Ghim"}
              </button>
            </span>
          ))}
        </nav>
      )}
      {pinned.length > 0 && (
        <nav className="workspace-pins" aria-label="Mục đã ghim">
          {pinned.map((to) => (
            <Link key={to} to={to}>
              {SECTIONS.find((section) => section.to === to)?.label || to}
            </Link>
          ))}
        </nav>
      )}
    </div>
  );
}

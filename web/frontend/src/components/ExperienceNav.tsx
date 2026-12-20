import { Link, useLocation } from "react-router-dom";

const LEVELS = [
  { to: "/ask", label: "Giao việc" },
  { to: "/work", label: "Kinh doanh" },
  { to: "/studio", label: "Chuyên nghiệp" },
  { to: "/govern", label: "Doanh nghiệp" },
];

export default function ExperienceNav() {
  const { pathname } = useLocation();
  return (
    <nav className="experience-nav" aria-label="Không gian làm việc">
      {LEVELS.map((level) => (
        <Link
          key={level.to}
          to={level.to}
          className={pathname === level.to ? "active" : ""}
        >
          {level.label}
        </Link>
      ))}
    </nav>
  );
}

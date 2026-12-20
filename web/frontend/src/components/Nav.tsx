import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import { BRAND } from "../brand";

const links = [
  { to: "/companies", label: "AI Company", highlight: true },
  { to: "/ask", label: "Giao việc" },
  { to: "/business", label: "For online shops" },
  { to: "/facebook-shop", label: "Facebook Shop" },
  { to: "/how-it-works", label: "How it works" },
  { to: "/download", label: "Download" },
  { to: "/pricing", label: "Pricing" },
];

export default function Nav() {
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const isConsole = pathname.startsWith("/console") || pathname.startsWith("/billing");

  return (
    <header className="site-header">
      <div className="layout nav">
        <Link to="/" className="nav-brand" onClick={() => setOpen(false)}>
          <img src="/brand/narna-logo.png" alt="Nana AI" className="nav-logo" />
        </Link>

        <button
          type="button"
          className="nav-toggle"
          aria-label="Toggle menu"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
        >
          {open ? "✕" : "☰"}
        </button>

        {!isConsole && (
          <>
            <div className={`nav-links ${open ? "nav-links-open" : ""}`}>
              <a href="/#get-app" onClick={() => setOpen(false)}>
                Get app
              </a>
              {links.map((l) => (
                <Link
                  key={l.to}
                  to={l.to}
                  className={
                    [
                      "highlight" in l && l.highlight ? "nav-highlight" : "",
                      pathname === l.to ||
                      ("highlight" in l && l.highlight && pathname === "/en" + l.to) ||
                      pathname.startsWith(l.to + "/") ||
                      (l.to.startsWith("/docs") && pathname.startsWith("/docs"))
                        ? "active"
                        : "",
                    ]
                      .filter(Boolean)
                      .join(" ")
                  }
                  onClick={() => setOpen(false)}
                >
                  {l.label}
                </Link>
              ))}
            </div>
            <div className="nav-actions">
              <a
                href={BRAND.github}
                target="_blank"
                rel="noreferrer"
                className="btn btn-secondary"
                onClick={() => setOpen(false)}
              >
                GitHub
              </a>
              <a href="/#get-app" className="btn btn-primary" onClick={() => setOpen(false)}>
                Get app
              </a>
            </div>
          </>
        )}
        {isConsole && (
          <div className={`nav-links ${open ? "nav-links-open" : ""}`}>
            <Link to="/docs" onClick={() => setOpen(false)}>
              Docs
            </Link>
            <Link to="/console" onClick={() => setOpen(false)}>
              Sessions
            </Link>
            <Link to="/console/decision" onClick={() => setOpen(false)}>
              Decision
            </Link>
            <Link to="/console/guardian" onClick={() => setOpen(false)}>
              Guardian
            </Link>
            <Link to="/billing" onClick={() => setOpen(false)}>
              Billing
            </Link>
          </div>
        )}
      </div>
    </header>
  );
}

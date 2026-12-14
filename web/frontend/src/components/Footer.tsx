import { Link } from "react-router-dom";
import { BRAND, SPEC } from "../brand";

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="layout-wide footer-inner">
        <div className="footer-brand">
          <Link to="/" style={{ textDecoration: "none" }}>
            <img
              src="/brand/narna-logo.png"
              alt="Nana AI"
              style={{ height: 56, width: "auto", marginBottom: 8 }}
            />
          </Link>
          <p>
            {BRAND.oneLiner} {SPEC.install}. MIT open source.
          </p>
        </div>
        <div className="footer-col">
          <p className="footer-col-title">Product</p>
          <Link to="/business">Nana đa kênh (VI)</Link>
          <Link to="/en/business">Nana multichannel (EN)</Link>
          <Link to="/facebook-shop">Facebook Shop (VI)</Link>
          <Link to="/en/facebook-shop">Facebook Shop (EN)</Link>
          <Link to="/how-it-works">Agent bot model</Link>
          <Link to="/download">Desktop bot</Link>
          <Link to="/pricing">Pricing</Link>
          <Link to="/ask">Ask (browser)</Link>
          <Link to="/console/decision">Decision Console</Link>
        </div>
        <div className="footer-col">
          <p className="footer-col-title">Open source</p>
          <a href={BRAND.github} target="_blank" rel="noreferrer">
            GitHub
          </a>
          <a href={BRAND.modelDoc} target="_blank" rel="noreferrer">
            AGENT-BOT-MODEL.md
          </a>
          <Link to="/docs">Docs</Link>
          <Link to="/sdk">SDK</Link>
          <Link to="/compatibility">Integrations</Link>
        </div>
        <div className="footer-col">
          <p className="footer-col-title">Community</p>
          <a href={BRAND.discord} target="_blank" rel="noreferrer">
            Discord
          </a>
          <Link to="/docs/quickstart">Quickstart</Link>
          <Link to="/terms">Terms</Link>
          <Link to="/privacy">Privacy</Link>
          <Link to="/data-deletion">Data deletion</Link>
          <Link to="/support">Support</Link>
          <Link to="/enterprise">Enterprise</Link>
        </div>
      </div>
      <div className="layout-wide footer-bottom">
        <p>
          {BRAND.legalEntity} · Vietnam enterprise no. {BRAND.enterpriseNo}
        </p>
        <p>
          Contact:{" "}
          <a href={`mailto:${BRAND.contactEmail}`}>{BRAND.contactEmail}</a> · {BRAND.name} · MIT
          open source
        </p>
        <p className="footer-legal-links">
          <Link to="/terms">Terms of Service</Link> · <Link to="/privacy">Privacy Policy</Link>
        </p>
      </div>
    </footer>
  );
}

import { Link } from "react-router-dom";
import { BRAND } from "../brand";

export default function Footer() {
  return (
    <footer className="site-footer">
      <div className="layout-wide footer-inner">
        <div className="footer-brand">
          <Link to="/" style={{ textDecoration: "none" }}>
            <img
              src="/brand/narna-logo.png"
              alt="NARNA"
              style={{ height: 56, width: "auto", marginBottom: 8 }}
            />
          </Link>
          <p>NARNA agent workspace. Plans, account, and legal pages stay available from here.</p>
        </div>
        <div className="footer-col">
          <p className="footer-col-title">Workspace</p>
          <Link to="/">Open NARNA</Link>
          <Link to="/settings">Plans</Link>
          <Link to="/account">Account</Link>
        </div>
        <div className="footer-col">
          <p className="footer-col-title">Legal</p>
          <Link to="/terms">Terms</Link>
          <Link to="/privacy">Privacy</Link>
          <Link to="/data-deletion">Data deletion</Link>
        </div>
      </div>
      <div className="layout-wide footer-bottom">
        <p>
          {BRAND.legalEntity} · Vietnam enterprise no. {BRAND.enterpriseNo}
        </p>
        <p>
          Contact:{" "}
          <a href={`mailto:${BRAND.contactEmail}`}>{BRAND.contactEmail}</a>
        </p>
        <p className="footer-legal-links">
          <Link to="/terms">Terms of Service</Link> · <Link to="/privacy">Privacy Policy</Link>
        </p>
      </div>
    </footer>
  );
}

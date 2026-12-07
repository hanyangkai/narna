import { Link } from "react-router-dom";
import LegalMarkdown from "../components/LegalMarkdown";
import privacySource from "../legal/privacy-policy-en.md?raw";

export default function Privacy() {
  return (
    <div className="layout-wide legal-page">
      <header className="page-header">
        <p className="pill-label">Legal</p>
      </header>
      <LegalMarkdown source={privacySource} />
      <p className="section-desc legal-page-footer">
        <Link to="/terms">Terms of Service</Link> · <Link to="/support">Support</Link> · <Link to="/">Home</Link>
      </p>
    </div>
  );
}
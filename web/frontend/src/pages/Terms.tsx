import { Link } from "react-router-dom";
import LegalMarkdown from "../components/LegalMarkdown";
import termsSource from "../legal/terms-of-service-en.md?raw";

export default function Terms() {
  return (
    <div className="layout-wide legal-page">
      <header className="page-header">
        <p className="pill-label">Legal</p>
      </header>
      <LegalMarkdown source={termsSource} />
      <p className="section-desc legal-page-footer">
        <Link to="/privacy">Privacy Policy</Link> · <Link to="/support">Support</Link> · <Link to="/">Home</Link>
      </p>
    </div>
  );
}
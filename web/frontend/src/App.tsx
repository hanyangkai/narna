import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation, useParams, useSearchParams } from "react-router-dom";
import Footer from "./components/Footer";
import Nav from "./components/Nav";
import Landing from "./pages/Landing";

const Ask = lazy(() => import("./pages/Ask"));
const Work = lazy(() => import("./pages/Work"));
const Studio = lazy(() => import("./pages/Studio"));
const Govern = lazy(() => import("./pages/Govern"));
const Benchmark = lazy(() => import("./pages/Benchmark"));
const Billing = lazy(() => import("./pages/Billing"));
const Compatibility = lazy(() => import("./pages/Compatibility"));
const Console = lazy(() => import("./pages/Console"));
const DecisionConsole = lazy(() => import("./pages/DecisionConsole"));
const Docs = lazy(() => import("./pages/Docs"));
const Download = lazy(() => import("./pages/Download"));
const Enterprise = lazy(() => import("./pages/Enterprise"));
const GuardianConsole = lazy(() => import("./pages/GuardianConsole"));
const Account = lazy(() => import("./pages/Account"));
const Checkout = lazy(() => import("./pages/Checkout"));
const Recover = lazy(() => import("./pages/Recover"));
const Signup = lazy(() => import("./pages/Signup"));
const HowItWorks = lazy(() => import("./pages/HowItWorks"));
const ModelsSettings = lazy(() => import("./pages/ModelsSettings"));
const PackageDetail = lazy(() => import("./pages/PackageDetail"));
const Packages = lazy(() => import("./pages/Packages"));
const PassportPage = lazy(() => import("./pages/PassportPage"));
const Playground = lazy(() => import("./pages/Playground"));
const Plugins = lazy(() => import("./pages/Plugins"));
const Pricing = lazy(() => import("./pages/Pricing"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Terms = lazy(() => import("./pages/Terms"));
const DataDeletion = lazy(() => import("./pages/DataDeletion"));
const AppWorkspace = lazy(() => import("./pages/app/AppWorkspace"));
const QualityCenter = lazy(() => import("./pages/QualityCenter"));
const FacebookShopVi = lazy(() =>
  import("./pages/facebookShop/FacebookShop").then((m) => ({ default: m.FacebookShopVi }))
);
const BusinessVi = lazy(() =>
  import("./pages/business/Business").then((m) => ({ default: m.BusinessVi }))
);
const BusinessEn = lazy(() =>
  import("./pages/business/Business").then((m) => ({ default: m.BusinessEn }))
);
const FacebookShopEn = lazy(() =>
  import("./pages/facebookShop/FacebookShop").then((m) => ({ default: m.FacebookShopEn }))
);
const Registry = lazy(() => import("./pages/Registry"));
const Rfcs = lazy(() => import("./pages/Rfcs"));
const RunDetail = lazy(() => import("./pages/RunDetail"));
const Sdk = lazy(() => import("./pages/Sdk"));
const SessionDetail = lazy(() => import("./pages/SessionDetail"));
const Specification = lazy(() => import("./pages/Specification"));
const Support = lazy(() => import("./pages/Support"));

function PageFallback() {
  return <div className="layout-wide page-loading" aria-live="polite" />;
}

function NotFound() {
  return (
    <div className="layout-wide" style={{ padding: "3rem 1rem" }}>
      <h1>Page not found</h1>
      <p>This address is not a NARNA page.</p>
      <p><a href="/">Home</a> · <a href="/app">AI Workspace</a></p>
    </div>
  );
}

function ShopTabRedirect({ tab }: { tab: string }) {
  const [params] = useSearchParams();
  const next = new URLSearchParams();
  next.set("tab", tab);
  const id = params.get("id");
  if (id) next.set("id", id);
  return <Navigate to={`/app/social-business?${next.toString()}`} replace />;
}

function CompanyInspectRedirect() {
  const { templateId } = useParams();
  const next = new URLSearchParams();
  next.set("tab", "company_inspect");
  if (templateId) next.set("template", templateId);
  return <Navigate to={`/app/social-business?${next.toString()}`} replace />;
}

function SocialBusinessRedirect() {
  const { search } = useLocation();
  return <Navigate to={`/app/social-business${search}`} replace />;
}

const IS_SHOP_HOST = typeof window !== "undefined" && window.location.hostname.startsWith("shop.");

export default function App() {
  const { pathname } = useLocation();
  const appShell = pathname === "/app" || pathname.startsWith("/app/") || pathname === "/admin/quality";
  const marketingChrome = !appShell;
  return (
    <>
      {marketingChrome && <Nav />}
      <main>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={IS_SHOP_HOST ? <SocialBusinessRedirect /> : <Landing />} />
            <Route path="/shop" element={<SocialBusinessRedirect />} />
            <Route path="/shop/*" element={<SocialBusinessRedirect />} />
            <Route path="/app" element={<AppWorkspace />} />
            <Route path="/app/social-business" element={<AppWorkspace />} />
            <Route path="/app/chat/:conversationId" element={<AppWorkspace />} />
            <Route path="/app/agents" element={<AppWorkspace />} />
            <Route path="/app/agents/:agentId" element={<AppWorkspace />} />
            <Route path="/app/companies" element={<AppWorkspace />} />
            <Route path="/app/companies/:companyId" element={<AppWorkspace />} />
            <Route path="/app/workflows" element={<AppWorkspace />} />
            <Route path="/app/knowledge" element={<AppWorkspace />} />
            <Route path="/app/integrations" element={<AppWorkspace />} />
            <Route path="/app/connections" element={<AppWorkspace />} />
            <Route path="/app/settings" element={<AppWorkspace />} />
            <Route path="/admin/quality" element={<QualityCenter />} />
            <Route path="/facebook-shop" element={<FacebookShopVi />} />
            <Route path="/en/facebook-shop" element={<FacebookShopEn />} />
            <Route path="/business" element={<BusinessVi />} />
            <Route path="/en/business" element={<BusinessEn />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/checkout" element={<Checkout />} />
            <Route path="/account" element={<Account />} />
            <Route path="/account/recover" element={<Recover />} />
            <Route path="/how-it-works" element={<HowItWorks />} />
            <Route path="/ask" element={<Ask />} />
            <Route path="/companies" element={<ShopTabRedirect tab="company" />} />
            <Route path="/companies/mine" element={<ShopTabRedirect tab="company_mine" />} />
            <Route path="/companies/build" element={<ShopTabRedirect tab="company_build" />} />
            <Route path="/companies/:templateId" element={<CompanyInspectRedirect />} />
            <Route path="/company" element={<ShopTabRedirect tab="company_command" />} />
            <Route path="/company/org" element={<ShopTabRedirect tab="company_org" />} />
            <Route path="/company/ceo" element={<ShopTabRedirect tab="company_ceo" />} />
            <Route path="/work" element={<Work />} />
            <Route path="/studio" element={<Studio />} />
            <Route path="/govern" element={<Govern />} />
            <Route path="/settings/models" element={<ModelsSettings />} />
            <Route path="/docs" element={<Docs />} />
            <Route path="/docs/:slug" element={<Docs />} />
            <Route path="/download" element={<Download />} />
            <Route path="/specification" element={<Specification />} />
            <Route path="/sdk" element={<Sdk />} />
            <Route path="/compatibility" element={<Compatibility />} />
            <Route path="/benchmark" element={<Benchmark />} />
            <Route path="/playground" element={<Playground />} />
            <Route path="/rfcs" element={<Rfcs />} />
            <Route path="/registry" element={<Registry />} />
            <Route path="/plugins" element={<Plugins />} />
            <Route path="/packages" element={<Packages />} />
            <Route path="/packages/:packageId" element={<PackageDetail />} />
            <Route path="/passport/:agentId" element={<PassportPage />} />
            <Route path="/enterprise" element={<Enterprise />} />
            <Route path="/pricing" element={<Pricing />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/data-deletion" element={<DataDeletion />} />
            <Route path="/support" element={<Support />} />
            <Route path="/billing" element={<Billing />} />
            <Route path="/console" element={<Console />} />
            <Route path="/console/decision" element={<DecisionConsole />} />
            <Route path="/console/guardian" element={<GuardianConsole />} />
            <Route path="/console/runs/:runId" element={<RunDetail />} />
            <Route path="/console/sessions/:sessionId" element={<SessionDetail />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      {marketingChrome && <Footer />}
    </>
  );
}
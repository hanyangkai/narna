import { lazy, Suspense } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import CompanyAppShell from "./components/CompanyAppShell";
import Footer from "./components/Footer";
import Nav from "./components/Nav";
import Landing from "./pages/Landing";

const Ask = lazy(() => import("./pages/Ask"));
const CompaniesHome = lazy(() => import("./pages/Companies").then((m) => ({ default: m.CompaniesHome })));
const CompanyInspect = lazy(() => import("./pages/Companies").then((m) => ({ default: m.CompanyInspect })));
const MyCompanies = lazy(() => import("./pages/Companies").then((m) => ({ default: m.MyCompanies })));
const CompanyBuild = lazy(() => import("./pages/Companies").then((m) => ({ default: m.CompanyBuild })));
const CompanyCommandCenter = lazy(() =>
  import("./pages/CompanyCommand").then((m) => ({ default: m.CompanyCommandCenter }))
);
const CompanyOrganization = lazy(() =>
  import("./pages/CompanyCommand").then((m) => ({ default: m.CompanyOrganization }))
);
const CompanyCeo = lazy(() => import("./pages/CompanyCommand").then((m) => ({ default: m.CompanyCeo })));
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
const ShopApp = lazy(() => import("./pages/shop/ShopApp"));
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

const IS_SHOP_HOST = typeof window !== "undefined" && window.location.hostname.startsWith("shop.");

export default function App() {
  const { pathname } = useLocation();
  const shopShell = IS_SHOP_HOST ? pathname === "/" : pathname === "/shop" || pathname.startsWith("/shop/");
  const companyApp = pathname === "/companies" || pathname.startsWith("/companies/") || pathname === "/company" || pathname.startsWith("/company/");
  const marketingChrome = !shopShell && !companyApp;
  return (
    <>
      {marketingChrome && <Nav />}
      <main>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={IS_SHOP_HOST ? <ShopApp /> : <Landing />} />
            <Route path="/shop" element={<ShopApp />} />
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
            <Route
              path="/companies"
              element={
                <CompanyAppShell>
                  <CompaniesHome />
                </CompanyAppShell>
              }
            />
            <Route
              path="/companies/mine"
              element={
                <CompanyAppShell>
                  <MyCompanies />
                </CompanyAppShell>
              }
            />
            <Route
              path="/companies/build"
              element={
                <CompanyAppShell>
                  <CompanyBuild />
                </CompanyAppShell>
              }
            />
            <Route
              path="/companies/:templateId"
              element={
                <CompanyAppShell>
                  <CompanyInspect />
                </CompanyAppShell>
              }
            />
            <Route
              path="/company"
              element={
                <CompanyAppShell>
                  <CompanyCommandCenter />
                </CompanyAppShell>
              }
            />
            <Route
              path="/company/org"
              element={
                <CompanyAppShell>
                  <CompanyOrganization />
                </CompanyAppShell>
              }
            />
            <Route
              path="/company/ceo"
              element={
                <CompanyAppShell>
                  <CompanyCeo />
                </CompanyAppShell>
              }
            />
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
          </Routes>
        </Suspense>
      </main>
      {marketingChrome && <Footer />}
    </>
  );
}
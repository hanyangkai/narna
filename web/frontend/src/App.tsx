import { lazy, Suspense } from "react";
import { MotionConfig } from "motion/react";
import { Navigate, Route, Routes, useLocation, useParams, useSearchParams } from "react-router-dom";
import Footer from "./components/Footer";
import Nav from "./components/Nav";
import { markShopEntry } from "./shopAccount";
const Account = lazy(() => import("./pages/Account"));
const Recover = lazy(() => import("./pages/Recover"));
const Signup = lazy(() => import("./pages/Signup"));
const Join = lazy(() => import("./pages/Join"));
const ModelsSettings = lazy(() => import("./pages/ModelsSettings"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Terms = lazy(() => import("./pages/Terms"));
const DataDeletion = lazy(() => import("./pages/DataDeletion"));
const QuotePage = lazy(() => import("./pages/QuotePage"));
const VoucherPage = lazy(() => import("./pages/VoucherPage"));
const AppWorkspace = lazy(() => import("./pages/app/AppWorkspace"));
const BoardPage = lazy(() => import("./pages/boards/BoardPage"));
const BusinessVi = lazy(() => import("./pages/business/Business").then((m) => ({ default: m.BusinessVi })));
const BusinessEn = lazy(() => import("./pages/business/Business").then((m) => ({ default: m.BusinessEn })));
const FacebookShopVi = lazy(() => import("./pages/facebookShop/FacebookShop").then((m) => ({ default: m.FacebookShopVi })));
const FacebookShopEn = lazy(() => import("./pages/facebookShop/FacebookShop").then((m) => ({ default: m.FacebookShopEn })));

function PageFallback() {
  return <div className="layout-wide page-loading" aria-live="polite" />;
}

function NotFound() {
  return <Navigate to="/" replace />;
}

function LegacyAppRedirect() {
  const location = useLocation();
  const next = location.pathname.replace(/^\/app/, "") || "/";
  return <Navigate to={`${next}${location.search}`} replace />;
}

function ShopTabRedirect({ tab }: { tab: string }) {
  const [params] = useSearchParams();
  const next = new URLSearchParams();
  next.set("tab", tab);
  const id = params.get("id");
  if (id) next.set("id", id);
  return <Navigate to={`/social-business?${next.toString()}`} replace />;
}

function CompanyInspectRedirect() {
  const { templateId } = useParams();
  const next = new URLSearchParams();
  next.set("tab", "company_inspect");
  if (templateId) next.set("template", templateId);
  return <Navigate to={`/social-business?${next.toString()}`} replace />;
}

function SocialBusinessRedirect() {
  const { search } = useLocation();
  markShopEntry();
  // A signed-out visitor from the shop pages creates a NARNA account first, then lands in Sales. Links that carry a tab or a result keep their target.
  if (!search && !localStorage.getItem("uap_api_key")) return <Navigate to="/signup" replace />;
  return <Navigate to={`/social-business${search}`} replace />;
}

const IS_SHOP_HOST = typeof window !== "undefined" && window.location.hostname.startsWith("shop.");

export default function App() {
  const { pathname } = useLocation();
  const accountChrome = ["/account", "/account/recover", "/recover", "/settings/models", "/terms", "/privacy", "/data-deletion"].includes(pathname);
  return (
    <MotionConfig reducedMotion="user">
      {accountChrome && <Nav />}
      <main>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={IS_SHOP_HOST ? <SocialBusinessRedirect /> : <AppWorkspace />} />
            <Route path="/shop" element={<SocialBusinessRedirect />} />
            <Route path="/shop/*" element={<SocialBusinessRedirect />} />
            <Route path="/social-business" element={<AppWorkspace />} />
            <Route path="/chat/:conversationId" element={<AppWorkspace />} />
            <Route path="/agents" element={<AppWorkspace />} />
            <Route path="/agents/:agentId" element={<AppWorkspace />} />
            <Route path="/agents/:agentId/customize" element={<AppWorkspace />} />
            <Route path="/companies" element={<AppWorkspace />} />
            <Route path="/companies/mine" element={<ShopTabRedirect tab="company_mine" />} />
            <Route path="/companies/build" element={<ShopTabRedirect tab="company_build" />} />
            <Route path="/companies/:companyId" element={<AppWorkspace />} />
            <Route path="/companies/:companyId/customize" element={<AppWorkspace />} />
            <Route path="/companies/:companyId/:section" element={<AppWorkspace />} />
            <Route path="/company" element={<ShopTabRedirect tab="company_command" />} />
            <Route path="/workflows" element={<AppWorkspace />} />
            <Route path="/knowledge" element={<AppWorkspace />} />
            <Route path="/integrations" element={<AppWorkspace />} />
            <Route path="/connections" element={<AppWorkspace />} />
            <Route path="/connections/setup" element={<AppWorkspace />} />
            <Route path="/connections/:providerId" element={<AppWorkspace />} />
            <Route path="/connections/:providerId/:connectionId" element={<AppWorkspace />} />
            <Route path="/admin/integrations" element={<AppWorkspace />} />
            <Route path="/settings" element={<AppWorkspace />} />
            <Route path="/runs" element={<AppWorkspace />} />
            <Route path="/boards" element={<AppWorkspace />} />
            <Route path="/boards/:boardId" element={<BoardPage />} />
            <Route path="/spaces" element={<AppWorkspace />} />
            <Route path="/spaces/:spaceId" element={<AppWorkspace />} />
            <Route path="/desk" element={<AppWorkspace />} />
            <Route path="/memory" element={<AppWorkspace />} />
            <Route path="/notifications" element={<AppWorkspace />} />
            <Route path="/network" element={<AppWorkspace />} />
            <Route path="/money" element={<AppWorkspace />} />
            <Route path="/bao-gia/:id" element={<QuotePage />} />
            <Route path="/learn" element={<AppWorkspace />} />
            <Route path="/documents" element={<AppWorkspace />} />
            <Route path="/documents/:docId" element={<AppWorkspace />} />
            <Route path="/projects" element={<AppWorkspace />} />
            <Route path="/projects/:projectId" element={<AppWorkspace />} />
            <Route path="/v/:token" element={<VoucherPage />} />
            <Route path="/business" element={<BusinessVi />} />
            <Route path="/en/business" element={<BusinessEn />} />
            <Route path="/facebook-shop" element={<FacebookShopVi />} />
            <Route path="/en/facebook-shop" element={<FacebookShopEn />} />
            <Route path="/app" element={<LegacyAppRedirect />} />
            <Route path="/app/*" element={<LegacyAppRedirect />} />
            <Route path="/join" element={<Join />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/checkout" element={<Navigate to="/settings" replace />} />
            <Route path="/upgrade" element={<Navigate to="/settings" replace />} />
            <Route path="/account" element={<Account />} />
            <Route path="/account/recover" element={<Recover />} />
            <Route path="/recover" element={<Recover />} />
            <Route path="/settings/models" element={<ModelsSettings />} />
            <Route path="/pricing" element={<Navigate to="/settings" replace />} />
            <Route path="/billing" element={<Navigate to="/settings" replace />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/data-deletion" element={<DataDeletion />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      {accountChrome && <Footer />}
    </MotionConfig>
  );
}

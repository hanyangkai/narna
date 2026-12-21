import { lazy, Suspense } from "react";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Footer from "./components/Footer";
import Nav from "./components/Nav";
const Account = lazy(() => import("./pages/Account"));
const Checkout = lazy(() => import("./pages/Checkout"));
const Upgrade = lazy(() => import("./pages/Upgrade"));
const Recover = lazy(() => import("./pages/Recover"));
const Signup = lazy(() => import("./pages/Signup"));
const ModelsSettings = lazy(() => import("./pages/ModelsSettings"));
const Privacy = lazy(() => import("./pages/Privacy"));
const Terms = lazy(() => import("./pages/Terms"));
const DataDeletion = lazy(() => import("./pages/DataDeletion"));
const ShopApp = lazy(() => import("./pages/shop/ShopApp"));
const AppWorkspace = lazy(() => import("./pages/app/AppWorkspace"));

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

const IS_SHOP_HOST = typeof window !== "undefined" && window.location.hostname.startsWith("shop.");

export default function App() {
  const { pathname } = useLocation();
  const accountChrome = ["/signup", "/checkout", "/upgrade", "/account", "/account/recover", "/settings/models", "/terms", "/privacy", "/data-deletion"].includes(pathname);
  return (
    <>
      {accountChrome && <Nav />}
      <main>
        <Suspense fallback={<PageFallback />}>
          <Routes>
            <Route path="/" element={IS_SHOP_HOST ? <ShopApp /> : <AppWorkspace />} />
            <Route path="/shop" element={<ShopApp />} />
            <Route path="/chat/:conversationId" element={<AppWorkspace />} />
            <Route path="/agents" element={<AppWorkspace />} />
            <Route path="/agents/:agentId" element={<AppWorkspace />} />
            <Route path="/companies" element={<AppWorkspace />} />
            <Route path="/companies/:companyId" element={<AppWorkspace />} />
            <Route path="/workflows" element={<AppWorkspace />} />
            <Route path="/knowledge" element={<AppWorkspace />} />
            <Route path="/integrations" element={<AppWorkspace />} />
            <Route path="/connections" element={<AppWorkspace />} />
            <Route path="/settings" element={<AppWorkspace />} />
            <Route path="/app" element={<LegacyAppRedirect />} />
            <Route path="/app/*" element={<LegacyAppRedirect />} />
            <Route path="/signup" element={<Signup />} />
            <Route path="/checkout" element={<Checkout />} />
            <Route path="/upgrade" element={<Upgrade />} />
            <Route path="/account" element={<Account />} />
            <Route path="/account/recover" element={<Recover />} />
            <Route path="/settings/models" element={<ModelsSettings />} />
            <Route path="/pricing" element={<Navigate to="/upgrade" replace />} />
            <Route path="/billing" element={<Navigate to="/settings" replace />} />
            <Route path="/terms" element={<Terms />} />
            <Route path="/privacy" element={<Privacy />} />
            <Route path="/data-deletion" element={<DataDeletion />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </Suspense>
      </main>
      {accountChrome && <Footer />}
    </>
  );
}
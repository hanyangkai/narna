import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import "./shop.css";
import AddonsTab from "./AddonsTab";
import AdsTab from "./AdsTab";
import AffiliatePane from "./AffiliatePane";
import AssistantTab from "./AssistantTab";
import LoyaltyTab from "./LoyaltyTab";
import AutomationsPage from "./AutomationsPage";
import BusinessOpsPage from "./BusinessOpsPage";
import ChannelsTab from "./ChannelsTab";
import CommerceWorkspace from "./CommerceWorkspace";
import VideoTab from "./VideoTab";
import WorkspaceHome from "./WorkspaceHome";
import ContentTab, { Inbox, Posts } from "./ContentTab";
import CareTab from "./CareTab";
import MessengerMenuTab from "./MessengerMenuTab";
import CustomersTab from "./CustomersTab";
import DashboardTab from "./DashboardTab";
import KnowledgeTab from "./KnowledgeTab";
import PlaygroundCard from "./PlaygroundCard";
import OrdersTab from "./OrdersTab";
import ShopSwitcher from "./ShopSwitcher";
import OverviewTab from "./OverviewTab";
import ShippingTab from "./shipping/ShippingTab";
import SkillsTab from "./SkillsTab";
import {
  AccountsPage,
  ActivityCard,
  AgentsPage,
  AutomationRules,
  CalendarPage,
  FaqPage,
  HealthPage,
  MarketingPage,
  PoliciesPage,
  ProductsEditor,
  RunsPage,
  SalesPage,
  SocialStatsPage,
  TasksPage,
  TeamPage,
  WorkspaceSettingsPage,
} from "./WorkspacePages";
import {
  ApprovalsPage,
  CustomAgentsPanel,
  DocumentsPage,
  FinancePage,
  FulfillmentPage,
  InventoryPage,
  MemoryPage,
  NotificationBell,
  ProjectsPage,
  SecurityPage,
  StoresPage,
} from "./RemainingPages";
import { AgentDetailPage, AgentHome, AgentsRoster, TemplatesPage } from "./AgentWorkspace";
import { CommandPage } from "./CommandPage";
import {
  CompanyBuildPage,
  CompanyCeoPage,
  CompanyCommandPage,
  CompanyHirePage,
  CompanyInspectPage,
  CompanyMinePage,
  CompanyOrgPage,
} from "./CompanyPages";
import { HelperAgentsPage } from "./HelperAgentsPage";
import { WorkspaceChat } from "./WorkspaceChat";
import BillingTab from "./BillingTab";
import { loginWithPassword, requestRecovery, signupAccount } from "../../api";
import SocialLoginButtons from "../../components/SocialLoginButtons";
import { api, API_BASE, getKey, KEY_STORAGE, SHOP_STORAGE, type Overview, type Preset, type ShopSummary } from "./shopApi";
import { notifyDesktop, rememberDesktopKey, restoreDesktopKey } from "./desktopBridge";
import { ApprovalsPane, AuditPane, DataPane, JobsPane, MembersPane } from "./TeamTab";
import { contentSection, resolvePage, type PageId } from "./nav";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";
import { useLang } from "../../i18n";
import { canonicalSocialTab, SOCIAL_GROUPS, socialGroupFor } from "./socialNav";
import SocialHome from "./SocialHome";

const TAB_EN: Record<string, string> = {
  chat: "New chat", home: "Home", assistant: "Assistant", skills: "Skills", overview: "Overview", business: "Business",
  company: "Hire a company", company_mine: "My companies", company_build: "Build a company", company_inspect: "Company details",
  company_command: "Command center", company_org: "Org chart", company_ceo: "AI CEO", helpers: "Helper agents",
  customers: "Shop customers", channels: "Channels", content: "Content", orders: "Shop orders", shipping: "Shipping",
  ads: "Ads", knowledge: "Knowledge", addons: "Add-ons", billing: "Billing",
  "sc-overview": "Sales overview", "sc-command": "Command", "sc-accounts": "Social accounts",
  videos: "Cut videos", "sc-studio": "Content studio", "sc-calendar": "Calendar", "sc-inbox": "Inbox", "sc-listening": "Listening",
  "sc-campaigns": "Campaigns", "sc-stores": "Stores", "sc-products": "Products", "sc-orders": "Channel orders",
  "sc-inventory": "Inventory", "sc-customers": "Channel customers", "sc-analytics": "Profit", "sc-agents": "Agents",
  "sc-integrations": "Integrations", members: "Team", audit: "Audit log", jobs: "Server jobs",
  approvals: "Approvals", data: "Data controls",
  agents: "Agents", templates: "Templates", tasks: "Tasks", command: "Dispatch", automations: "Automations", runs: "Runs",
  agent: "Agent", ops: "To do", projects: "Projects", documents: "Documents", team: "Team",
  accounts: "Accounts", social: "Posts", calendar: "Calendar", inbox: "Inbox", comments: "Comments", social_stats: "Social results",
  stores: "Stores", products: "Products", inventory: "Inventory", fulfillment: "Fulfillment",
  sales: "Sales", marketing: "Marketing", finance: "Finance", memory: "Decisions",
  faq: "FAQ", policies: "Policies", health: "Connection health",
  workspace: "Workspace", security: "Security",
};

const PAGE_VI: Record<string, string> = {
  chat: "Chat mới", home: "Trang chủ", assistant: "Trợ lý", skills: "Kỹ năng", overview: "Vận hành shop", business: "Tổng quan kinh doanh",
  company: "Thuê công ty", company_mine: "Công ty của tôi", company_build: "Dựng công ty", company_inspect: "Chi tiết công ty",
  company_command: "Trung tâm điều hành", company_org: "Sơ đồ tổ chức", company_ceo: "AI CEO", helpers: "Agent phụ",
  customers: "Khách hàng", channels: "Kênh bán hàng", content: "Page & Nội dung", orders: "Đơn hàng", shipping: "Vận chuyển",
  ads: "Quảng cáo FB", knowledge: "Kiến thức Shop", addons: "Tiện ích mở rộng", billing: "Thanh toán",
  "sc-overview": "Tổng quan bán hàng", "sc-command": "Giao việc", "sc-accounts": "Tài khoản MXH",
  videos: "Cắt ghép video", "sc-studio": "Xưởng nội dung", "sc-calendar": "Lịch nội dung", "sc-inbox": "Hộp thư chung", "sc-listening": "Lắng nghe MXH",
  "sc-campaigns": "Chiến dịch", "sc-stores": "Cửa hàng", "sc-products": "Sản phẩm", "sc-orders": "Đơn đa kênh",
  "sc-inventory": "Tồn kho", "sc-customers": "Khách đa kênh", "sc-analytics": "Lợi nhuận", "sc-agents": "Đội AI",
  "sc-integrations": "Tích hợp", members: "Thành viên", audit: "Nhật ký", jobs: "Việc máy chủ",
  approvals: "Duyệt", data: "Dữ liệu",
  agents: "Agent của tôi", templates: "Mẫu agent", tasks: "Công việc", command: "Điều phối", automations: "Luồng việc", runs: "Nhật ký",
  agent: "Chi tiết agent", ops: "Việc cần làm", projects: "Dự án", documents: "Tài liệu", team: "Đội ngũ",
  accounts: "Tài khoản", social: "Nội dung", calendar: "Lịch đăng", inbox: "Hộp thư", comments: "Bình luận", social_stats: "Hiệu quả",
  stores: "Cửa hàng", products: "Sản phẩm", inventory: "Tồn kho", fulfillment: "Giao hàng",
  sales: "Bán hàng", marketing: "Marketing", finance: "Tài chính", memory: "Quyết định",
  faq: "FAQ", policies: "Chính sách", health: "Sức khỏe kết nối",
  workspace: "Workspace", security: "Bảo mật",
};

type Section = { id: string; vi: string; en: string; icon: string; home: string; pages: string[] };

const SECTIONS: Section[] = [
  { id: "overview", vi: "Tổng quan", en: "Overview", icon: "🏠", home: "chat", pages: ["chat", "home"] },
  { id: "company", vi: "Công ty AI", en: "AI Company", icon: "🏢", home: "company", pages: ["company", "company_mine", "company_build", "company_inspect", "company_command", "company_org", "company_ceo"] },
  { id: "helpers", vi: "Agent phụ", en: "Helper agents", icon: "🧩", home: "helpers", pages: ["helpers"] },
  { id: "business", vi: "Kinh doanh", en: "Business", icon: "📈", home: "business", pages: ["business", "overview", "ops", "customers", "shipping", "projects", "documents", "team"] },
  { id: "social", vi: "Nội dung & MXH", en: "Social & Content", icon: "📣", home: "sc-studio", pages: ["sc-studio", "videos", "sc-calendar", "sc-inbox", "sc-accounts", "accounts", "social", "calendar", "inbox", "comments", "channels", "content", "sc-listening", "sc-campaigns", "ads", "social_stats"] },
  { id: "commerce", vi: "Thương mại", en: "Commerce", icon: "🧾", home: "sc-overview", pages: ["sc-overview", "sc-stores", "stores", "sc-products", "products", "orders", "sc-orders", "inventory", "sc-inventory", "sc-customers", "fulfillment"] },
  { id: "workforce", vi: "Đội AI", en: "AI Workforce", icon: "🤖", home: "sc-agents", pages: ["sc-agents", "agents", "templates", "sc-command", "tasks", "command", "automations", "runs"] },
  { id: "automations", vi: "Tự động hóa", en: "Automations", icon: "✨", home: "skills", pages: ["skills", "addons"] },
  { id: "analytics", vi: "Phân tích", en: "Analytics", icon: "💹", home: "sc-analytics", pages: ["sc-analytics", "sales", "marketing", "finance", "memory"] },
  { id: "knowledge", vi: "Tri thức & bộ nhớ", en: "Knowledge & Memory", icon: "📚", home: "knowledge", pages: ["knowledge", "faq", "policies"] },
  { id: "integrations", vi: "Tích hợp", en: "Integrations", icon: "🔌", home: "sc-integrations", pages: ["sc-integrations", "health"] },
  { id: "settings", vi: "Cài đặt", en: "Settings", icon: "⚙️", home: "billing", pages: ["billing", "workspace", "members", "approvals", "audit", "jobs", "data", "security"] },
];

const MOBILE_PRIMARY = ["overview", "social", "commerce", "workforce"];
const STAFF_PAGES = new Set(["chat", "home", "agents", "tasks", "command", "overview", "inbox", "comments", "orders", "inventory", "customers", "fulfillment", "sc-inbox", "sc-orders", "sc-inventory", "sc-customers"]);

function sectionFor(tab: string): Section {
  return SECTIONS.find((section) => section.pages.includes(tab)) ?? SECTIONS[0];
}

type LoginMode = "signup" | "login" | "magic" | "member";

function Login({ onKey, error, lang, onLang }: { onKey: (k: string, shopName?: string) => void; error?: string | null; lang: "vi" | "en"; onLang: (lang: "vi" | "en") => void }) {
  const en = lang === "en";
  const [mode, setMode] = useState<LoginMode>("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shopName, setShopName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  const switchTo = (m: LoginMode) => {
    setMode(m);
    setErr(null);
    setSent(false);
  };

  const onSignup = async () => {
    setBusy(true);
    setErr(null);
    try {
      const pw = password.trim() ? password : undefined;
      if (pw && (pw.length < 8 || pw.length > 64)) {
        setErr(en ? "Password must be 8 to 64 characters." : "Mật khẩu phải từ 8 đến 64 ký tự.");
        return;
      }
      const out = await signupAccount(email.trim(), shopName.trim() || undefined, "shop", pw);
      localStorage.setItem(KEY_STORAGE, out.apiKey);
      onKey(out.apiKey, shopName.trim() || undefined);
    } catch (e) {
      const msg = errMsg(e);
      if (/đã có tài khoản|already registered/i.test(msg)) {
        setMode("login");
        setErr(en ? "This email already has an account. Sign in with a password or an email link." : "Email này đã có tài khoản. Đăng nhập bằng mật khẩu hoặc gửi link đăng nhập.");
      } else {
        setErr(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  const onPasswordLogin = async () => {
    setBusy(true);
    setErr(null);
    try {
      const out = await loginWithPassword(email.trim(), password);
      localStorage.setItem(KEY_STORAGE, out.apiKey);
      onKey(out.apiKey);
    } catch (e) {
      const msg = errMsg(e);
      if (/invalid email or password/i.test(msg)) {
        setErr(en ? "Email or password is incorrect. Try again, or use an email link." : "Email hoặc mật khẩu không đúng. Thử lại, hoặc dùng link đăng nhập.");
      } else {
        setErr(msg);
      }
    } finally {
      setBusy(false);
    }
  };

  const onMemberLogin = async () => {
    setBusy(true);
    setErr(null);
    try {
      const res = await fetch(`${API_BASE}/v1/shop/member-login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const body = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Không đăng nhập được");
      localStorage.setItem(KEY_STORAGE, body.apiKey);
      if (body.shopId) localStorage.setItem(SHOP_STORAGE, String(body.shopId));
      onKey(body.apiKey);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const onMagicLink = async () => {
    setBusy(true);
    setErr(null);
    try {
      await requestRecovery(email.trim(), "shop");
      setSent(true);
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const validEmail = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim());
  const passwordOk = password.length >= 8 && password.length <= 64;

  return (
    <div className="shop-auth-page">
      <aside className="shop-auth-aside">
        <div className="shop-auth-brand">
          <span className="shop-logo" aria-hidden>N</span>
          <div>
            <strong>Nana Shop</strong>
            <small>Đội ngũ AI trước, vận hành khi cần</small>
          </div>
        </div>
        <div>
          <h2>Đội ngũ AI sẵn sàng làm việc.</h2>
          <p>Đăng nhập để gặp agent, giao việc và duyệt hành động. Không gian kinh doanh vẫn mở khi bạn cần.</p>
          <ul className="shop-auth-points">
            <li>Xem agent đang làm việc và việc đang mở</li>
            <li>Tạo agent từ kỹ năng Nana đã có, rồi giao việc</li>
            <li>Đơn hàng, hộp thư và nội dung vẫn nằm trong workspace</li>
          </ul>
        </div>
        <p>Dành cho chủ shop bán online tại Việt Nam.</p>
      </aside>
      <div className="shop-auth">
      <div className="shop-auth-brand">
        <span className="shop-logo" aria-hidden>N</span>
        <div>
          <strong>NARNA</strong>
          <small>{lang === "en" ? "Business operations" : "Quản trị và vận hành doanh nghiệp"}</small>
        </div>
      </div>
      <Card>
        <button type="button" className="btn btn-ghost" onClick={() => onLang(en ? "vi" : "en")}>{en ? "VI" : "EN"}</button>
        <div className="shop-auth-tabs" role="tablist" aria-label={en ? "Create account or sign in" : "Đăng ký hoặc đăng nhập"}>
          <button type="button" role="tab" aria-selected={mode === "signup"} className={mode === "signup" ? "on" : ""} onClick={() => switchTo("signup")}>
            {lang === "en" ? "Create account" : "Tạo tài khoản"}
          </button>
          <button type="button" role="tab" aria-selected={mode !== "signup"} className={mode !== "signup" ? "on" : ""} onClick={() => switchTo("login")}>
            {lang === "en" ? "Sign in" : "Đăng nhập"}
          </button>
        </div>

        {error && mode !== "signup" && <Notice kind="error">{en ? "Your session expired. Sign in again." : "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại."}</Notice>}
        {err && <Notice kind="error">{err}</Notice>}

        {(mode === "signup" || mode === "login") && (
          <SocialLoginButtons
            next="/social-business"
            product="shop"
            labelPrefix={en ? "Continue with" : "Tiếp tục với"}
            className="shop-social-login"
          />
        )}

        {mode === "signup" && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && !busy) onSignup(); }}>
            <p className="shop-muted">{en ? "Try Pro free for 7 days, no card required. Then Free, Pro $20, or Business $40." : "Dùng thử Pro 7 ngày, không cần thẻ. Sau đó chọn Free, Pro $20 hoặc Business $40 giúp bạn."}</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{en ? "Shop name" : "Tên shop"}</span>
              <input value={shopName} onChange={(e) => setShopName(e.target.value)} placeholder={en ? "Example: May Fashion" : "Ví dụ: Thời trang Mây"} />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{en ? "Password" : "Mật khẩu"} <span className="shop-field-hint">{en ? "(optional, 8–64 characters)" : "(tuỳ chọn, 8–64 ký tự)"}</span></span>
              <input
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={en ? "Leave blank to use an email link" : "Để trống nếu chỉ dùng link email"}
              />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail}>
              {busy ? (en ? "Creating…" : "Đang tạo…") : (en ? "Create account and start" : "Tạo tài khoản và bắt đầu")}
            </button>
            <p className="shop-muted shop-auth-foot">
              {en ? "Creating an account means you agree to the " : "Bấm tạo tài khoản là bạn đồng ý với "}<Link to="/terms">{en ? "Terms" : "Điều khoản"}</Link>{en ? " and " : " và "}<Link to="/privacy">{en ? "Privacy Policy" : "Chính sách quyền riêng tư"}</Link>.
            </p>
          </form>
        )}

        {mode === "login" && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && passwordOk && !busy) onPasswordLogin(); }}>
            <p className="shop-muted">{en ? "Sign in with email and password." : "Đăng nhập bằng email và mật khẩu."}</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">{en ? "Password" : "Mật khẩu"}</span>
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={en ? "Your password" : "Mật khẩu của bạn"}
              />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail || !passwordOk}>
              {busy ? (en ? "Signing in…" : "Đang đăng nhập…") : (en ? "Sign in" : "Đăng nhập")}
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("magic")}>{en ? "Email me a sign-in link" : "Gửi link đăng nhập qua email"}</button>
              {" · "}
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("member")}>{en ? "Team member" : "Thành viên"}</button>
            </p>
          </form>
        )}

        {mode === "magic" && !sent && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && !busy) onMagicLink(); }}>
            <p className="shop-muted">{en ? "Enter the email you registered. NARNA sends a sign-in link. No password needed." : "Nhập email bạn đã đăng ký. Nana gửi link đăng nhập vào email, không cần mật khẩu."}</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail}>
              {busy ? (en ? "Sending…" : "Đang gửi…") : (en ? "Send sign-in link" : "Gửi link đăng nhập")}
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("login")}>{en ? "← Sign in with password" : "← Đăng nhập bằng mật khẩu"}</button>
            </p>
          </form>
        )}

        {mode === "magic" && sent && (
          <Notice kind="ok">
            {en ? "A sign-in link was sent to " : "Đã gửi link đăng nhập tới "}<strong>{email.trim()}</strong>{en ? ". Open the email and use the link within 1 hour. If it is missing, check Spam or write to ed@narna.org." : ". Mở email và bấm «Đăng nhập Nana» (link dùng trong 1 giờ). Không thấy thư? Kiểm tra mục Spam hoặc viết cho ed@narna.org."}
          </Notice>
        )}

      </Card>
      <p className="shop-muted shop-auth-help">
        {en ? "Need help? Write to " : "Cần hỗ trợ? Viết cho "}<a href="mailto:ed@narna.org">ed@narna.org</a> · <Link to="/business">{en ? "What can NARNA do?" : "Nana làm được gì?"}</Link>
      </p>
      </div>
    </div>
  );
}

function Onboarding({ onCreated, hasShops, onCancel, initialName, showPresets }: { onCreated: (id: number) => void; hasShops: boolean; onCancel: () => void; initialName?: string; showPresets: boolean }) {
  // Internal demo presets (our own pilot pages) are only listed with ?mau=1, never to a new seller.
  const presets = useAsync(() => (showPresets ? api<{ presets: Preset[] }>("/presets") : Promise.resolve({ presets: [] as Preset[] })), [showPresets]);
  const [choice, setChoice] = useState("custom");
  const [name, setName] = useState(initialName || "");
  const autoStarted = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const create = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = choice === "custom" ? { name, reuse_if_any: Boolean(initialName && !hasShops) } : { preset: choice, reuse_if_any: Boolean(initialName && !hasShops) };
      const out = await api<{ shop: ShopSummary }>("/shops", { method: "POST", json: body });
      onCreated(out.shop.id);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  // Seller typed the shop name at signup: create the shop right away, no extra screen.
  useEffect(() => {
    const guard = `narna_autocreate_${initialName || ""}`;
    if (initialName && !hasShops && !autoStarted.current && !sessionStorage.getItem(guard)) {
      autoStarted.current = true;
      sessionStorage.setItem(guard, "1");
      create();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="shop-onboard">
    <div className="shop-center">
      <Card title="Thiết lập shop của bạn">
        <p>{showPresets ? "Chọn mẫu để bắt đầu nhanh. Bạn có thể sửa mọi thông tin trong «Kiến thức Shop»." : "Đặt tên shop. Sau đó bạn kết nối Facebook Page và dạy Nana sản phẩm, giá, chính sách trong «Kiến thức Shop»."}</p>
        {error && <Notice kind="error">{error}</Notice>}
        {showPresets && (
        <div className="shop-presets" role="radiogroup" aria-label="Chọn mẫu shop">
          {presets.data?.presets.map((p) => (
            <button key={p.key} type="button" role="radio" aria-checked={choice === p.key} className={`shop-preset ${choice === p.key ? "shop-preset-on" : ""}`} onClick={() => setChoice(p.key)}>
              <strong>{p.title}</strong>
              {p.primary && <Badge tone="ok">Pilot chính</Badge>}
              <span className="shop-muted">{p.subtitle}</span>
              <span className="shop-muted">Page ID {p.page_id}</span>
            </button>
          ))}
          <button type="button" role="radio" aria-checked={choice === "custom"} className={`shop-preset ${choice === "custom" ? "shop-preset-on" : ""}`} onClick={() => setChoice("custom")}>
            <strong>Shop trống</strong>
            <span className="shop-muted">Tự nhập thông tin từ đầu</span>
          </button>
        </div>
        )}
        {choice === "custom" && (
          <label className="shop-field">
            <span className="shop-field-label">Tên shop</span>
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy || (choice === "custom" && !name.trim())} onClick={create}>
            {busy ? "Đang tạo…" : "Tạo shop"}
          </button>
          {hasShops && (
            <button className="btn btn-secondary" type="button" onClick={onCancel}>
              Hủy
            </button>
          )}
        </div>
      </Card>
    </div>
    </div>
  );
}

export default function ShopApp({ embedded = false }: { embedded?: boolean }) {
  const [key, setKey] = useState(getKey());
  const [params, setParams] = useSearchParams();
  const rawTab = params.get("tab") || "";
  const resolvedTab = embedded
    ? canonicalSocialTab(rawTab || "overview")
    : rawTab === "assistant" ? "chat" : PAGE_VI[rawTab] ? rawTab : resolvePage(rawTab || null);
  const baseTab = embedded ? resolvedTab : PAGE_VI[resolvedTab] ? resolvedTab : "chat";
  const assistantOpen = !embedded && (rawTab === "assistant" || params.get("assistant") === "1");
  const { lang, setLang, t } = useLang();
  const [query, setQuery] = useState("");
  const [notesOpen, setNotesOpen] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const labelOf = (key: string) => (lang === "en" ? TAB_EN[key] || PAGE_VI[key] || key : PAGE_VI[key] || key);
  const sectionLabel = (item: Section) => (lang === "en" ? item.en : item.vi);
  const [shopId, setShopId] = useState<number | null>(() => Number(localStorage.getItem(SHOP_STORAGE)) || null);
  const [adding, setAdding] = useState(false);
  const [pendingName, setPendingName] = useState<string | undefined>(undefined);
  const [createError, setCreateError] = useState<string | null>(null);
  const creating = useRef(false);

  useEffect(() => {
    document.title = lang === "en" ? "NARNA — Social business" : "NARNA — Bán hàng";
  }, [lang]);

  useEffect(() => {
    if (key) return;
    restoreDesktopKey(KEY_STORAGE).then((saved) => {
      if (saved) {
        localStorage.setItem(KEY_STORAGE, saved);
        setKey(saved);
      }
    });
  }, [key]);

  const shops = useAsync(() => (key ? api<{ shops: ShopSummary[] }>("/shops") : Promise.resolve(null)), [key]);
  const session = useAsync(() => (key ? api<{ role: string; can_write: boolean; can_admin: boolean }>("/session") : Promise.resolve(null)), [key]);
  const canWrite = session.data?.can_write !== false;
  const canAdmin = session.data?.can_admin !== false;
  const list = shops.data?.shops ?? [];
  const current = list.find((s) => s.id === shopId) ?? list[0] ?? null;
  const overview = useAsync(() => (current ? api<Overview>(`/shops/${current.id}`) : Promise.resolve(null)), [current?.id]);
  const channels = useAsync(() => (current ? api<{ channels: { status: string }[] }>(`/shops/${current.id}/channels`) : Promise.resolve(null)), [current?.id]);
  const marketplaces = useAsync(() => (current ? api<{ marketplaces: { accounts: { status: string }[] }[] }>(`/shops/${current.id}/marketplaces`) : Promise.resolve(null)), [current?.id]);
  const tiktok = useAsync(() => (current ? api<{ connections: { status: string }[] }>(`/tiktok-shop/shops/${current.id}/status`) : Promise.resolve(null)), [current?.id]);
  const channelActive = (channels.data?.channels ?? []).some((channel) => channel.status === "connected")
    || (overview.data?.pages ?? []).some((page) => page.status === "connected")
    || (marketplaces.data?.marketplaces ?? []).some((market) => market.accounts.some((account) => account.status === "connected"))
    || (tiktok.data?.connections ?? []).some((connection) => connection.status === "connected");
  const activationKnown = Boolean(channels.data || channels.error);
  const tab = embedded && !rawTab
    ? (channelActive ? "overview" : "start")
    : !embedded && !rawTab && current && activationKnown && !channelActive ? "channels" : baseTab;
  const teachTab = tabIsTeach(tab);

  useEffect(() => {
    if (embedded || rawTab || !current || !activationKnown || channelActive) return;
    const next = new URLSearchParams(params);
    next.set("tab", "channels");
    setParams(next, { replace: true });
  }, [embedded, rawTab, current, activationKnown, channelActive, params, setParams]);

  useEffect(() => {
    if (!embedded) return;
    const raw = params.get("tab");
    if (!raw) {
      if (!current || !activationKnown || overview.loading) return;
      const next = new URLSearchParams(params);
      next.set("tab", channelActive ? "overview" : "start");
      setParams(next, { replace: true });
      return;
    }
    const nextTab = canonicalSocialTab(raw);
    if (nextTab === raw) return;
    const next = new URLSearchParams(params);
    next.set("tab", nextTab);
    setParams(next, { replace: true });
  }, [embedded, params, setParams, current, activationKnown, channelActive, overview.loading]);
  const section = sectionFor(tab);
  const reloadOverview = useCallback(() => overview.reload(), [overview]);
  const refreshActivation = useRef(() => {});
  refreshActivation.current = () => {
    channels.reload();
    overview.reload();
    marketplaces.reload();
    tiktok.reload();
  };

  useEffect(() => {
    const refresh = () => refreshActivation.current();
    window.addEventListener("narna-social-channels", refresh);
    return () => window.removeEventListener("narna-social-channels", refresh);
  }, []);

  useEffect(() => {
    if (!key || shops.loading || !shops.data || list.length > 0 || creating.current) return;
    if (session.loading) return;
    if (session.data?.role && session.data.role !== "owner") return;
    creating.current = true;
    setCreateError(null);
    void api<{ shop: ShopSummary }>("/shops", { method: "POST", json: { reuse_if_any: true } })
      .then((out) => {
        localStorage.setItem(SHOP_STORAGE, String(out.shop.id));
        setShopId(out.shop.id);
        shops.reload();
      })
      .catch((err: unknown) => {
        creating.current = false;
        setCreateError(errMsg(err));
      });
    // shops.reload changes every render; the creating guard keeps this to one request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, shops.loading, shops.data, list.length, session.loading, session.data?.role]);

  useEffect(() => {
    const waiting = (overview.data?.needs_human ?? 0) + (overview.data?.new_orders ?? 0);
    if (waiting > 0) notifyDesktop("NARNA", lang === "en" ? `${waiting} items need attention` : `${waiting} việc cần xử lý`);
  }, [overview.data?.needs_human, overview.data?.new_orders, lang]);

  const goto = (t: string, extra?: Record<string, string>) => {
    const next = new URLSearchParams();
    if (t === "assistant") {
      next.set("tab", tab);
      next.set("assistant", "1");
    } else {
      const pageId = embedded ? canonicalSocialTab(t) : PAGE_VI[t] ? t : resolvePage(t);
      next.set("tab", pageId);
      if (extra) {
        for (const [key, value] of Object.entries(extra)) next.set(key, value);
      }
      if (assistantOpen) next.set("assistant", "1");
      if (params.get("mau") === "1") next.set("mau", "1");
    }
    setParams(next);
    setMoreOpen(false);
    setNotesOpen(false);
  };

  const closeAssistant = () => {
    const next = new URLSearchParams();
    next.set("tab", tab);
    setParams(next);
  };

  if (embedded && !key) {
    return <div className="shop-center shop-muted">{t("social.signIn")}</div>;
  }
  if (!key || (shops.error && !shops.data)) {
    return (
      <Login
        lang={lang}
        onKey={(k, name) => {
          setPendingName(name);
          rememberDesktopKey(KEY_STORAGE, k);
          setKey(k);
        }}
        error={key ? shops.error : null}
        onLang={setLang}
      />
    );
  }
  if (shops.loading && !shops.data) return <div className="shop-center shop-muted">{t("social.loading")}</div>;
  if (createError) return <div className="shop-center"><p className="shop-muted">{createError}</p></div>;
  if (adding || list.length === 0) {
    return <div className="shop-center shop-muted">{t("social.opening")}</div>;
  }
  if (embedded && !rawTab && !activationKnown) {
    return <div className="shop-center shop-muted">{t("social.loading")}</div>;
  }

  // After switching shops the old shop's numbers stay in memory until the new ones arrive: never show them.
  const ov = overview.data?.shop.id === current?.id ? overview.data : null;
  const alertCount = (ov?.needs_human ?? 0) + (ov?.new_orders ?? 0);
  const role = session.data?.role;
  const visibleSections = SECTIONS.map((item) => ({
    ...item,
    pages: item.pages.filter((pageId) => {
      if (role === "staff") return STAFF_PAGES.has(pageId);
      if (role === "manager") return pageId !== "billing" && pageId !== "security";
      return true;
    }),
  })).filter((item) => item.pages.length > 0);
  const visibleSection = visibleSections.find((item) => item.id === section.id) ?? section;
  const searchHits = query.trim().length < 1 ? [] : visibleSections.flatMap((item) =>
    item.pages
      .filter((page) => `${sectionLabel(item)} ${labelOf(page)}`.toLowerCase().includes(query.trim().toLowerCase()))
      .map((page) => ({ page, label: `${sectionLabel(item)} · ${labelOf(page)}` })),
  ).slice(0, 8);
  const socialGroup = socialGroupFor(tab);
  if (embedded) {
    return (
      <div className="shop-app shop-shell shop-embedded">
        <div className="shop-social-chrome">
          {current && (
            <ShopSwitcher
              shops={list}
              current={current}
              canManage={session.data?.role === "owner"}
              onOpen={(id, isNew) => {
                localStorage.setItem(SHOP_STORAGE, String(id));
                setShopId(id);
                if (isNew) {
                  shops.reload();
                  goto("start");
                }
              }}
              onChanged={() => { shops.reload(); overview.reload(); }}
            />
          )}
          <div className="shop-social-tabs" role="tablist" aria-label={t("page.social")}>
            {SOCIAL_GROUPS.map((group) => (
              <button
                key={group.id}
                type="button"
                role="tab"
                aria-selected={socialGroup.id === group.id}
                className={socialGroup.id === group.id ? "on" : ""}
                onClick={() => goto(group.home)}
              >
                {t(group.label)}
                {group.id === "inbox" && ov && ov.needs_human > 0 && <span className="shop-dot">{ov.needs_human}</span>}
                {group.id === "commerce" && ov && ov.new_orders > 0 && <span className="shop-dot">{ov.new_orders}</span>}
              </button>
            ))}
          </div>
          {socialGroup.views.length > 1 && (
            <div className="shop-social-subnav" role="tablist" aria-label={t(socialGroup.label)}>
              {socialGroup.views.map((view) => (
                <button
                  key={view.tab}
                  type="button"
                  role="tab"
                  aria-selected={tab === view.tab}
                  className={tab === view.tab ? "on" : ""}
                  onClick={() => goto(view.tab)}
                >
                  {t(view.label)}
                </button>
              ))}
            </div>
          )}
        </div>
        <main className="shop-main shop-social-main">
          {!channelActive && socialGroup.id !== "affiliate" && (
            <p className="shop-activate" role="status">
              {teachTab ? t("social.teachBeforeChannel") : t("social.inactive")}
              {tab !== "channels" && (
                <button type="button" className="shop-link" onClick={() => goto("channels")}>
                  {t("social.connectChannel")}
                </button>
              )}
            </p>
          )}
          {overview.error && <Notice kind="error">{overview.error}</Notice>}
          {session.data && !session.data.can_write && (
            <Notice kind="info">{t("social.readOnly")}</Notice>
          )}
          {current && ov && (
            <EmbeddedSocialPage
              key={current.id}
              tab={tab}
              shop={current}
              overview={ov}
              goto={goto}
              reloadOverview={reloadOverview}
              lang={lang}
              canAdmin={canAdmin}
            />
          )}
          {!ov && !overview.error && <p className="shop-muted">{t("social.loading")}</p>}
        </main>
      </div>
    );
  }
  return (
    <div className={`shop-app shop-shell${embedded ? " shop-embedded" : ""}`}>
      <header className="shop-topbar">
        <div className="shop-brand">
          <span className="shop-logo" aria-hidden>N</span>
          <div>
            <strong>{lang === "en" ? "Social business" : "Bán hàng"}</strong>
            <small>{channelActive ? (lang === "en" ? "Active" : "Đang hoạt động") : (lang === "en" ? "Connect a channel to activate" : "Kết nối một kênh để kích hoạt")}</small>
          </div>
        </div>
        <div className="shop-search">
          <label className="shop-sr" htmlFor="shop-nav-search">{lang === "en" ? "Search workspace" : "Tìm trong không gian làm việc"}</label>
          <input
            id="shop-nav-search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={lang === "en" ? "Go to a module" : "Đi tới một module"}
          />
          {searchHits.length > 0 && (
            <div className="shop-search-hits" role="listbox">
              {searchHits.map((hit) => (
                <button key={hit.page} type="button" onClick={() => { goto(hit.page); setQuery(""); }}>
                  {hit.label}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="shop-topbar-right">
          {ov?.mode === "mock" && <Badge tone="info">{lang === "en" ? "Trial mode" : "Chế độ thử nghiệm"}</Badge>}
          <button type="button" className="btn btn-secondary" onClick={() => goto("assistant")}>
            {lang === "en" ? "Assistant" : "Trợ lý"}
          </button>
          <button type="button" className="btn btn-ghost" aria-expanded={notesOpen} onClick={() => setNotesOpen((open) => !open)}>
            {lang === "en" ? "Alerts" : "Cần xử lý"}{alertCount > 0 ? ` (${alertCount})` : ""}
          </button>
          <button type="button" className="btn btn-ghost" onClick={() => setLang(lang === "vi" ? "en" : "vi")}>{lang === "vi" ? "EN" : "VI"}</button>
          <select aria-label={lang === "en" ? "Workspace" : "Không gian làm việc"} value={current?.id} onChange={(e) => { localStorage.setItem(SHOP_STORAGE, e.target.value); setShopId(Number(e.target.value)); }}>
            {list.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          {current && <NotificationBell shop={current} goto={goto} />}
          {!embedded && (
            <button
              type="button"
              className="btn btn-ghost"
              onClick={() => {
                localStorage.removeItem(KEY_STORAGE);
                rememberDesktopKey(KEY_STORAGE, "");
                setKey("");
              }}
            >
              {lang === "en" ? "Sign out" : "Đăng xuất"}
            </button>
          )}
        </div>
        {notesOpen && (
          <div className="shop-notes" role="dialog" aria-label={lang === "en" ? "Alerts" : "Cần xử lý"}>
            {(ov?.needs_human ?? 0) > 0 && (
              <button type="button" className="shop-link" onClick={() => goto("content")}>
                {lang === "en" ? "Conversations waiting for a person" : "Hội thoại cần người xử lý"}: {ov?.needs_human}
              </button>
            )}
            {(ov?.new_orders ?? 0) > 0 && (
              <button type="button" className="shop-link" onClick={() => goto("orders")}>
                {lang === "en" ? "New orders" : "Đơn mới"}: {ov?.new_orders}
              </button>
            )}
            {alertCount === 0 && <p className="shop-muted">{lang === "en" ? "Nothing is waiting on you." : "Không có việc đang chờ."}</p>}
          </div>
        )}
      </header>

      <div className={`shop-body ${assistantOpen ? "with-assistant" : ""}`}>
        <nav className="shop-nav" aria-label={lang === "en" ? "Workspace" : "Điều hướng"}>
          <div className="shop-nav-section">{lang === "en" ? "Workspace" : "Không gian"}</div>
          {visibleSections.map((item) => (
            <button
              key={item.id}
              type="button"
              aria-current={section.id === item.id ? "page" : undefined}
              className={`shop-nav-item ${section.id === item.id ? "active" : ""}`}
              onClick={() => {
                if (item.home === "chat") {
                  sessionStorage.setItem("narna_new_chat", "1");
                  window.dispatchEvent(new Event("narna-new-chat"));
                }
                goto(item.pages.includes(item.home) ? item.home : item.pages[0]);
              }}
            >
              <span aria-hidden>{item.icon}</span>
              <span>{sectionLabel(item)}</span>
              {item.id === "social" && ov && ov.needs_human > 0 && <span className="shop-dot">{ov.needs_human}</span>}
              {item.id === "commerce" && ov && ov.new_orders > 0 && <span className="shop-dot">{ov.new_orders}</span>}
            </button>
          ))}
          <div className="shop-nav-foot">
            <Link to="/privacy">{lang === "en" ? "Privacy" : "Quyền riêng tư"}</Link> · <Link to="/terms">{lang === "en" ? "Terms" : "Điều khoản"}</Link> · <Link to="/data-deletion">{lang === "en" ? "Delete data" : "Xóa dữ liệu"}</Link>
          </div>
        </nav>

        <main className={tab === "chat" ? "shop-main shop-main-chat" : "shop-main"}>
          {!channelActive && (
            <p className="shop-activate" role="status">
              {teachTab
                ? (lang === "en"
                  ? "You can teach Nana and try the bot now. Connect a channel when you want customer messages."
                  : "Bạn dạy Nana và thử bot được ngay. Kết nối kênh khi muốn nhận tin từ khách.")
                : (lang === "en"
                  ? "Social business stays inactive until a channel is connected. No name is required."
                  : "Bán hàng chỉ hoạt động sau khi kết nối một kênh. Không cần đặt tên.")}
              {tab !== "channels" && (
                <button type="button" className="shop-link" onClick={() => goto("channels")}>
                  {lang === "en" ? "Connect a channel" : "Kết nối kênh"}
                </button>
              )}
            </p>
          )}
          {tab !== "chat" && visibleSection.pages.length > 1 && (
            <div className="shop-subnav" role="tablist" aria-label={sectionLabel(visibleSection)}>
              {visibleSection.pages.map((page) => (
                <button
                  key={page}
                  type="button"
                  role="tab"
                  aria-selected={tab === page}
                  className={tab === page ? "on" : ""}
                  onClick={() => {
                    if (page === "chat") {
                      sessionStorage.setItem("narna_new_chat", "1");
                      window.dispatchEvent(new Event("narna-new-chat"));
                    }
                    goto(page);
                  }}
                >
                  {labelOf(page)}
                </button>
              ))}
            </div>
          )}
          {overview.error && tab !== "chat" && <Notice kind="error">{overview.error}</Notice>}
          {session.data && !session.data.can_write && tab !== "chat" && (
            <Notice kind="info">{lang === "en" ? "This account can read the workspace and cannot change shop data." : "Tài khoản này chỉ xem, không sửa dữ liệu shop."}</Notice>
          )}
          {current && tab === "chat" && <WorkspaceChat goto={goto} />}
          {current && tab !== "chat" && ov && (
            <>
              {tab === "home" && <WorkspaceHome shop={current} lang={lang} goto={goto} />}
              {tab === "skills" && <SkillsTab shop={current} lang={lang} />}
              {tab === "overview" && <OverviewTab overview={ov} goto={goto} lang={lang} />}
              {tab === "business" && <DashboardTab shop={current} overview={ov} goto={goto} lang={lang} />}
              {tab === "customers" && <CustomersTab shop={current} lang={lang} />}
              {tab === "channels" && <ChannelsTab shop={current} goto={goto} lang={lang} />}
              {tab === "content" && <ContentTab shop={current} overview={ov} reloadOverview={reloadOverview} lang={lang} />}
              {tab === "orders" && <OrdersTab shop={current} lang={lang} />}
              {tab === "shipping" && <ShippingTab shop={current} lang={lang} />}
              {tab === "ads" && <AdsTab shop={current} overview={ov} reloadOverview={reloadOverview} goto={goto} lang={lang} />}
              {tab === "knowledge" && <KnowledgeTab shop={current} lang={lang} />}
              {tab === "addons" && <AddonsTab shop={current} lang={lang} />}
              {tab === "billing" && <BillingTab shop={current} overview={ov} reloadOverview={reloadOverview} lang={lang} />}
              {tab === "members" && <MembersPane lang={lang} canAdmin={canAdmin} />}
              {tab === "approvals" && <ApprovalsPane shop={current} lang={lang} canAdmin={canAdmin} />}
              {tab === "audit" && <AuditPane shop={current} lang={lang} />}
              {tab === "jobs" && <JobsPane shop={current} lang={lang} canWrite={canWrite} />}
              {tab === "data" && <DataPane shop={current} lang={lang} />}
              {tab.startsWith("sc-") && <CommerceWorkspace shop={current} tab={tab} goto={goto} lang={lang} />}
              {!["home", "skills", "overview", "business", "customers", "channels", "content", "orders", "shipping", "ads", "knowledge", "addons", "billing", "members", "approvals", "audit", "jobs", "data"].includes(tab) && !tab.startsWith("sc-") && (
                <ShopPage
                  page={resolvePage(tab)}
                  section={contentSection(resolvePage(tab))}
                  shop={current}
                  overview={ov}
                  goto={goto}
                  reloadOverview={reloadOverview}
                  role={session.data?.role}
                  agentRef={params.get("agent") || ""}
                  openAgent={(ref) => {
                    const next = new URLSearchParams();
                    next.set("tab", "agent");
                    next.set("agent", ref);
                    if (assistantOpen) next.set("assistant", "1");
                    setParams(next);
                  }}
                  lang={lang}
                />
              )}
            </>
          )}
          {tab !== "chat" && !ov && !overview.error && <p className="shop-muted">{lang === "en" ? "Loading…" : "Đang tải…"}</p>}
        </main>

        {assistantOpen && current && (
          <aside className="shop-assistant" aria-label={lang === "en" ? "Assistant" : "Trợ lý"}>
            <div className="shop-assistant-head">
              <strong>{lang === "en" ? "Assistant" : "Trợ lý"}</strong>
              <span className="shop-muted">{sectionLabel(section)}</span>
              <button type="button" className="btn btn-ghost" onClick={closeAssistant}>{lang === "en" ? "Close" : "Đóng"}</button>
            </div>
            <AssistantTab shop={current} lang={lang} />
          </aside>
        )}
      </div>

      <nav className="shop-bottom" aria-label={lang === "en" ? "Primary" : "Điều hướng chính"}>
        {visibleSections.filter((item) => MOBILE_PRIMARY.includes(item.id)).map((item) => (
          <button key={item.id} type="button" className={section.id === item.id ? "active" : ""} onClick={() => goto(item.pages.includes(item.home) ? item.home : item.pages[0])}>
            <span aria-hidden>{item.icon}</span>
            <span>{sectionLabel(item)}</span>
          </button>
        ))}
        <button type="button" className={moreOpen || !MOBILE_PRIMARY.includes(section.id) ? "active" : ""} onClick={() => setMoreOpen((open) => !open)}>
          <span aria-hidden>⋯</span>
          <span>{lang === "en" ? "More" : "Thêm"}</span>
        </button>
      </nav>
      {moreOpen && (
        <div className="shop-more" role="dialog" aria-label={lang === "en" ? "More modules" : "Thêm module"}>
          {visibleSections.filter((item) => !MOBILE_PRIMARY.includes(item.id)).map((item) => (
            <button key={item.id} type="button" onClick={() => goto(item.pages.includes(item.home) ? item.home : item.pages[0])}>{sectionLabel(item)}</button>
          ))}
        </div>
      )}
    </div>
  );
}

function tabIsTeach(tab: string): boolean {
  return tab === "start" || tab === "knowledge" || tab === "playground";
}

const EMBEDDED_COMMERCE = new Set([
  "sc-calendar", "sc-campaigns", "sc-stores", "sc-products",
  "sc-inventory", "sc-orders", "sc-customers", "sc-accounts", "sc-integrations", "sc-analytics",
]);

function EmbeddedSocialPage({
  tab,
  shop,
  overview,
  goto,
  reloadOverview,
  lang,
  canAdmin,
}: {
  tab: string;
  shop: ShopSummary;
  overview: Overview;
  goto: (tab: string, extra?: Record<string, string>) => void;
  reloadOverview: () => void;
  lang: "vi" | "en";
  canAdmin: boolean;
}) {
  if (tab === "start") return <ShopStart goto={goto} lang={lang} />;
  if (tab === "overview") return <SocialHome shop={shop} overview={overview} goto={goto} />;
  if (tab === "sc-inbox") return <Inbox shop={shop} lang={lang} />;
  if (tab === "care-vouchers" || tab === "care-points") return <LoyaltyTab key={`${shop.id}-${tab}`} shop={shop} lang={lang} tab={tab} />;
  if (tab === "care-menu") return <MessengerMenuTab key={shop.id} shop={shop} lang={lang} />;
  if (tab.startsWith("care-")) return <CareTab key={`${shop.id}-${tab}`} shop={shop} lang={lang} tab={tab} />;
  if (tab === "sc-studio") return <div className="shop-stack"><CommerceWorkspace shop={shop} tab={tab} goto={goto} lang={lang} /><Posts shop={shop} overview={overview} lang={lang} /></div>;
  if (EMBEDDED_COMMERCE.has(tab)) return <CommerceWorkspace shop={shop} tab={tab} goto={goto} lang={lang} />;
  if (tab.startsWith("af-")) return <AffiliatePane shop={shop} tab={tab} goto={goto} lang={lang} canAdmin={canAdmin} />;
  if (tab === "comments") return <ContentTab shop={shop} overview={overview} reloadOverview={reloadOverview} lang={lang} section="comments" />;
  if (tab === "approvals") return <ApprovalsPane shop={shop} lang={lang} canAdmin={canAdmin} />;
  if (tab === "videos") return <VideoTab shop={shop} goto={goto} lang={lang} />;
  if (tab === "ads") return <AdsTab shop={shop} overview={overview} reloadOverview={reloadOverview} goto={goto} lang={lang} />;
  if (tab === "shipping") return <ShippingTab shop={shop} lang={lang} />;
  if (tab === "fulfillment") return <FulfillmentPage shop={shop} goto={goto} />;
  if (tab === "channels") return <ChannelsTab shop={shop} goto={goto} lang={lang} />;
  if (tab === "business") return <DashboardTab shop={shop} overview={overview} goto={goto} lang={lang} />;
  if (tab === "knowledge") return <KnowledgeTab shop={shop} lang={lang} />;
  if (tab === "playground") return <PlaygroundCard shop={shop} lang={lang} />;
  if (tab === "billing") return <BillingTab shop={shop} overview={overview} reloadOverview={reloadOverview} lang={lang} />;
  return <SocialHome shop={shop} overview={overview} goto={goto} />;
}

function ShopStart({ goto, lang }: { goto: (tab: string) => void; lang: "vi" | "en" }) {
  const en = lang === "en";
  const steps = [
    { tab: "knowledge", title: en ? "Teach Nana" : "Dạy Nana", lead: en ? "Add products, prices, policies, and answers." : "Nhập sản phẩm, giá, chính sách và câu trả lời." },
    { tab: "playground", title: en ? "Try the bot" : "Thử bot", lead: en ? "Ask as a customer and check the reply." : "Hỏi như một khách hàng và xem Nana trả lời." },
    { tab: "channels", title: en ? "Connect Facebook" : "Kết nối Facebook", lead: en ? "Choose the shop Page. You can do this after teaching Nana." : "Chọn Page của shop. Làm bước này sau khi đã dạy Nana." },
  ];
  return (
    <div className="shop-stack">
      <h2>{en ? "Start" : "Bắt đầu"}</h2>
      <p className="shop-muted">{en ? "Three steps before Nana talks to customers." : "Ba bước trước khi Nana trả lời khách."}</p>
      <ol className="shop-start-steps">
        {steps.map((step, index) => (
          <li key={step.tab}>
            <strong>{index + 1}. {step.title}</strong>
            <p className="shop-muted">{step.lead}</p>
            <button type="button" className="btn btn-primary" onClick={() => goto(step.tab)}>{en ? "Open" : "Mở"}</button>
          </li>
        ))}
      </ol>
    </div>
  );
}

function ShopPage({
  page,
  section,
  shop,
  overview,
  goto,
  reloadOverview,
  role,
  agentRef,
  openAgent,
  lang,
}: {
  page: PageId;
  section: ReturnType<typeof contentSection>;
  shop: ShopSummary;
  overview: Overview;
  goto: (tab: string, extra?: Record<string, string>) => void;
  reloadOverview: () => void;
  role?: string;
  agentRef: string;
  openAgent: (ref: string) => void;
  lang: "vi" | "en";
}) {
  if (page === "assistant") return <AssistantTab shop={shop} lang={lang} />;
  if (page.startsWith("sc-")) return <CommerceWorkspace shop={shop} tab={page} goto={goto} lang={lang} />;
  if (page === "videos") return <VideoTab shop={shop} goto={goto} lang={lang} />;
  if (page === "skills") return <SkillsTab shop={shop} lang={lang} />;
  if (page === "home") return <><WorkspaceHome shop={shop} lang={lang} goto={goto} /><AgentHome shop={shop} overview={overview} role={role} goto={goto} openAgent={openAgent} /></>;
  if (page === "company") return <CompanyHirePage goto={goto} />;
  if (page === "company_inspect") return <CompanyInspectPage goto={goto} />;
  if (page === "company_build") return <CompanyBuildPage goto={goto} />;
  if (page === "company_mine") return <CompanyMinePage goto={goto} />;
  if (page === "company_command") return <CompanyCommandPage goto={goto} />;
  if (page === "company_org") return <CompanyOrgPage goto={goto} />;
  if (page === "company_ceo") return <CompanyCeoPage goto={goto} />;
  if (page === "helpers") return <HelperAgentsPage shop={shop} goto={goto} />;
  if (page === "agent") return <AgentDetailPage shop={shop} agentRef={agentRef} role={role} goto={goto} />;
  if (page === "templates") return <TemplatesPage shop={shop} goto={goto} />;
  if (page === "overview") return <><OverviewTab overview={overview} goto={goto} lang={lang} /><ActivityCard shop={shop} goto={goto} /></>;
  if (page === "ops") return <BusinessOpsPage shop={shop} goto={goto} />;
  if (page === "tasks") return <TasksPage shop={shop} role={role} goto={goto} />;
  if (page === "command") return <CommandPage shop={shop} role={role} goto={goto} />;
  if (page === "projects") return <ProjectsPage shop={shop} />;
  if (page === "documents") return <DocumentsPage shop={shop} />;
  if (page === "team" || page === "members") return <TeamPage shop={shop} />;
  if (page === "accounts") return <AccountsPage shop={shop} goto={goto} />;
  if (page === "calendar") return <CalendarPage shop={shop} goto={goto} />;
  if (page === "social_stats") return <SocialStatsPage shop={shop} />;
  if (page === "business") return <DashboardTab shop={shop} overview={overview} goto={goto} lang={lang} />;
  if (page === "sales") return <SalesPage shop={shop} />;
  if (page === "marketing") return <MarketingPage shop={shop} />;
  if (page === "finance") return <FinancePage shop={shop} />;
  if (page === "customers") return <CustomersTab shop={shop} lang={lang} />;
  if (page === "channels") return <ChannelsTab shop={shop} goto={goto} lang={lang} />;
  if (page === "health") return <HealthPage shop={shop} goto={goto} />;
  if (section) return <ContentTab shop={shop} overview={overview} reloadOverview={reloadOverview} section={section} lang={lang} />;
  if (page === "stores") return <StoresPage currentId={shop.id} onSelect={(id) => { localStorage.setItem(SHOP_STORAGE, String(id)); window.location.assign("/shop"); }} goto={goto} />;
  if (page === "orders") return <OrdersTab shop={shop} lang={lang} />;
  if (page === "products") return <ProductsEditor shop={shop} />;
  if (page === "inventory") return <InventoryPage shop={shop} />;
  if (page === "shipping") return <ShippingTab shop={shop} lang={lang} />;
  if (page === "fulfillment") return <FulfillmentPage shop={shop} goto={goto} />;
  if (page === "ads") return <AdsTab shop={shop} overview={overview} reloadOverview={reloadOverview} goto={goto} lang={lang} />;
  if (page === "agents") return <><AgentsRoster shop={shop} openAgent={openAgent} goto={goto} />{role !== "staff" && <AgentsPage shop={shop} goto={goto} />}<CustomAgentsPanel shop={shop} role={role} /></>;
  if (page === "runs") return <><ActivityCard shop={shop} goto={goto} /><RunsPage shop={shop} /></>;
  if (page === "automations") return <><AutomationsPage shop={shop} goto={goto} /><AutomationRules shop={shop} /></>;
  if (page === "knowledge") return <KnowledgeTab shop={shop} lang={lang} />;
  if (page === "faq") return <FaqPage shop={shop} />;
  if (page === "policies") return <PoliciesPage shop={shop} />;
  if (page === "memory") return <MemoryPage shop={shop} />;
  if (page === "addons") return <AddonsTab shop={shop} lang={lang} />;
  if (page === "workspace") return <WorkspaceSettingsPage shop={shop} overview={overview} reloadOverview={reloadOverview} />;
  if (page === "billing") return <BillingTab shop={shop} overview={overview} reloadOverview={reloadOverview} lang={lang} />;
  if (page === "approvals") return <ApprovalsPage shop={shop} />;
  if (page === "security") return <SecurityPage shop={shop} />;
  return <AgentHome shop={shop} overview={overview} role={role} goto={goto} openAgent={openAgent} />;
}

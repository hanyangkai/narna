import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import "./shop.css";
import AddonsTab from "./AddonsTab";
import AdsTab from "./AdsTab";
import AssistantTab from "./AssistantTab";
import AutomationsPage from "./AutomationsPage";
import BusinessOpsPage from "./BusinessOpsPage";
import ChannelsTab from "./ChannelsTab";
import CommerceWorkspace from "./CommerceWorkspace";
import WorkspaceHome from "./WorkspaceHome";
import ContentTab from "./ContentTab";
import CustomersTab from "./CustomersTab";
import DashboardTab from "./DashboardTab";
import KnowledgeTab from "./KnowledgeTab";
import OrdersTab from "./OrdersTab";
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
import { api, API_BASE, getKey, KEY_STORAGE, SHOP_STORAGE, type Overview, type Preset, type ShopSummary } from "./shopApi";
import { contentSection, MODULES, moduleFor, pageMeta, resolvePage, type PageId } from "./nav";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type LoginMode = "signup" | "login" | "magic" | "key" | "member";

function Login({ onKey, error }: { onKey: (k: string, shopName?: string) => void; error?: string | null }) {
  const [mode, setMode] = useState<LoginMode>("signup");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [shopName, setShopName] = useState("");
  const [key, setKeyInput] = useState("");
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
        setErr("Mật khẩu phải từ 8 đến 64 ký tự.");
        return;
      }
      const out = await signupAccount(email.trim(), shopName.trim() || undefined, "shop", pw);
      localStorage.setItem(KEY_STORAGE, out.apiKey);
      onKey(out.apiKey, shopName.trim() || undefined);
    } catch (e) {
      const msg = errMsg(e);
      if (/đã có tài khoản|already registered/i.test(msg)) {
        setMode("login");
        setErr("Email này đã có tài khoản. Đăng nhập bằng mật khẩu hoặc gửi link đăng nhập.");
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
        setErr("Email hoặc mật khẩu không đúng. Thử lại, hoặc dùng link đăng nhập / mã truy cập.");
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
          <strong>Nana Shop</strong>
          <small>Đội ngũ AI trước, vận hành khi cần</small>
        </div>
      </div>
      <Card>
        <div className="shop-auth-tabs" role="tablist" aria-label="Đăng ký hoặc đăng nhập">
          <button type="button" role="tab" aria-selected={mode === "signup"} className={mode === "signup" ? "on" : ""} onClick={() => switchTo("signup")}>
            Tạo tài khoản
          </button>
          <button type="button" role="tab" aria-selected={mode !== "signup"} className={mode !== "signup" ? "on" : ""} onClick={() => switchTo("login")}>
            Đăng nhập
          </button>
        </div>

        {error && mode !== "signup" && <Notice kind="error">Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.</Notice>}
        {err && <Notice kind="error">{err}</Notice>}

        {mode === "signup" && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && !busy) onSignup(); }}>
            <p className="shop-muted">Gói Free: 300 tin nhắn AI mỗi tháng, không cần thẻ. Nâng cấp sau bằng VietQR nếu cần.</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Tên shop</span>
              <input value={shopName} onChange={(e) => setShopName(e.target.value)} placeholder="Ví dụ: Thời trang Mây" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Mật khẩu <span className="shop-field-hint">(tuỳ chọn, 8–64 ký tự)</span></span>
              <input
                type="password"
                autoComplete="new-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Để trống nếu chỉ dùng link email"
              />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail}>
              {busy ? "Đang tạo…" : "Tạo tài khoản và bắt đầu"}
            </button>
            <p className="shop-muted shop-auth-foot">
              Bấm tạo tài khoản là bạn đồng ý với <Link to="/terms">Điều khoản</Link> và <Link to="/privacy">Chính sách quyền riêng tư</Link>.
            </p>
          </form>
        )}

        {mode === "login" && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && passwordOk && !busy) onPasswordLogin(); }}>
            <p className="shop-muted">Đăng nhập bằng email và mật khẩu.</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Mật khẩu</span>
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Mật khẩu của bạn"
              />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail || !passwordOk}>
              {busy ? "Đang đăng nhập…" : "Đăng nhập"}
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("magic")}>Gửi link đăng nhập qua email</button>
              {" · "}
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("key")}>Đăng nhập bằng mã truy cập</button>
              {" · "}
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("member")}>Thành viên</button>
            </p>
          </form>
        )}

        {mode === "member" && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && passwordOk && !busy) onMemberLogin(); }}>
            <p className="shop-muted">Thành viên đăng nhập bằng email và mật khẩu chủ shop đã cấp.</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Mật khẩu</span>
              <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail || !passwordOk}>
              {busy ? "Đang đăng nhập…" : "Đăng nhập thành viên"}
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("login")}>← Đăng nhập chủ shop</button>
            </p>
          </form>
        )}

        {mode === "magic" && !sent && (
          <form onSubmit={(e) => { e.preventDefault(); if (validEmail && !busy) onMagicLink(); }}>
            <p className="shop-muted">Nhập email bạn đã đăng ký. Nana gửi link đăng nhập vào email, không cần mật khẩu.</p>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="ban@email.com" />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={busy || !validEmail}>
              {busy ? "Đang gửi…" : "Gửi link đăng nhập"}
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("login")}>← Đăng nhập bằng mật khẩu</button>
              {" · "}
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("key")}>Mã truy cập</button>
            </p>
          </form>
        )}

        {mode === "magic" && sent && (
          <Notice kind="ok">
            Đã gửi link đăng nhập tới <strong>{email.trim()}</strong>. Mở email và bấm «Đăng nhập Nana» (link dùng trong 1 giờ). Không thấy thư? Kiểm tra mục Spam hoặc viết cho ed@narna.org.
          </Notice>
        )}

        {mode === "key" && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const k = key.trim();
              if (k) {
                localStorage.setItem(KEY_STORAGE, k);
                onKey(k);
              }
            }}
          >
            <label className="shop-field">
              <span className="shop-field-label">Mã truy cập (API key)</span>
              <input type="password" autoComplete="off" value={key} onChange={(e) => setKeyInput(e.target.value)} placeholder="uap_live_…" />
            </label>
            <button className="btn btn-primary shop-auth-submit" type="submit" disabled={!key.trim()}>
              Vào Nana
            </button>
            <p className="shop-muted shop-auth-foot">
              <button type="button" className="shop-linkbtn" onClick={() => switchTo("login")}>← Đăng nhập bằng mật khẩu</button>
            </p>
          </form>
        )}
      </Card>
      <p className="shop-muted shop-auth-help">
        Cần hỗ trợ? Viết cho <a href="mailto:ed@narna.org">ed@narna.org</a> · <Link to="/business">Nana làm được gì?</Link>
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
      const body = choice === "custom" ? { name } : { preset: choice };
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
    if (initialName && !hasShops && !autoStarted.current) {
      autoStarted.current = true;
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

export default function ShopApp() {
  const [key, setKey] = useState(getKey());
  const [params, setParams] = useSearchParams();
  const page = resolvePage(params.get("tab"));
  const [lang, setLang] = useState<"vi" | "en">(() => (localStorage.getItem("narna_lang") === "en" ? "en" : "vi"));
  const [shopId, setShopId] = useState<number | null>(() => Number(localStorage.getItem(SHOP_STORAGE)) || null);
  const [adding, setAdding] = useState(false);
  const [pendingName, setPendingName] = useState<string | undefined>(undefined);
  const [assistantOpen, setAssistantOpen] = useState(false);

  useEffect(() => {
    document.title = "Nana — Không gian agent";
  }, []);

  const shops = useAsync(() => (key ? api<{ shops: ShopSummary[] }>("/shops") : Promise.resolve(null)), [key]);
  const list = shops.data?.shops ?? [];
  const current = list.find((s) => s.id === shopId) ?? list[0] ?? null;
  const overview = useAsync(() => (current ? api<Overview>(`/shops/${current.id}`) : Promise.resolve(null)), [current?.id]);
  const session = useAsync(() => (current ? api<{ role: string }>(`/shops/${current.id}/session`) : Promise.resolve(null)), [current?.id]);
  const reloadOverview = useCallback(() => overview.reload(), [overview]);

  const goto = (t: string, extra?: Record<string, string>) => {
    const next = resolvePage(t);
    if (next === "assistant") {
      setAssistantOpen(true);
      return;
    }
    const nextParams: Record<string, string> = { tab: next, ...(extra || {}) };
    if (params.get("mau") === "1") nextParams.mau = "1";
    setParams(nextParams);
  };

  const openAgent = (ref: string) => {
    const nextParams: Record<string, string> = { tab: "agent", agent: ref };
    if (params.get("mau") === "1") nextParams.mau = "1";
    setParams(nextParams);
  };

  if (!key || (shops.error && !shops.data)) {
    return (
      <Login
        onKey={(k, name) => {
          setPendingName(name);
          setKey(k);
        }}
        error={key ? shops.error : null}
      />
    );
  }
  if (shops.loading && !shops.data) return <div className="shop-center shop-muted">Đang tải…</div>;
  if (adding || list.length === 0) {
    return (
      <Onboarding
        hasShops={list.length > 0}
        initialName={list.length === 0 ? pendingName : undefined}
        showPresets={params.get("mau") === "1"}
        onCancel={() => setAdding(false)}
        onCreated={(id) => {
          localStorage.setItem(SHOP_STORAGE, String(id));
          setShopId(id);
          setAdding(false);
          setPendingName(undefined);
          shops.reload();
        }}
      />
    );
  }

  const ov = overview.data;
  const meta = pageMeta(page);
  const section = contentSection(page);
  const activeModule = moduleFor(page);
  const role = session.data?.role;
  const visibleModules = MODULES.map((mod) => ({
    ...mod,
    pages: mod.pages.filter((item) => {
      if (role === "staff") return ["chat", "home", "agents", "tasks", "command", "overview", "inbox", "comments", "orders", "inventory", "customers", "fulfillment", "sc-inbox", "sc-orders", "sc-inventory", "sc-customers"].includes(item.id);
      if (role === "manager") return item.id !== "billing" && item.id !== "security";
      return true;
    }),
  })).filter((mod) => mod.pages.length > 0);
  return (
    <div className="shop-app shop-shell">
      <header className="shop-topbar">
        <div className="shop-brand">
          <span className="shop-logo" aria-hidden>N</span>
          <div>
            <strong>Nana</strong>
            <small>AI Workspace</small>
          </div>
        </div>
        <div className="shop-topbar-right">
          {ov?.mode === "mock" && <Badge tone="info">{lang === "en" ? "Trial mode" : "Chế độ thử nghiệm"}</Badge>}
          <button type="button" className="btn btn-ghost" onClick={() => {
            const next = lang === "vi" ? "en" : "vi";
            localStorage.setItem("narna_lang", next);
            setLang(next);
          }}>{lang === "vi" ? "EN" : "VI"}</button>
          {ov && ov.needs_human > 0 && (
            <button type="button" className="shop-alert" onClick={() => goto("inbox")}>
              {ov.needs_human} cần người
            </button>
          )}
          {ov && ov.new_orders > 0 && (
            <button type="button" className="shop-alert" onClick={() => goto("orders")}>
              {ov.new_orders} đơn mới
            </button>
          )}
          <select aria-label="Chọn shop" value={current?.id} onChange={(e) => { localStorage.setItem(SHOP_STORAGE, e.target.value); setShopId(Number(e.target.value)); }}>
            {list.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          {session.data?.role === "owner" ? (
            <button type="button" className="btn btn-secondary" onClick={() => setAdding(true)}>
              + Shop
            </button>
          ) : null}
          {current && <NotificationBell shop={current} goto={goto} />}
          <button type="button" className="btn btn-secondary" aria-expanded={assistantOpen} onClick={() => setAssistantOpen((v) => !v)}>
            Trợ lý
          </button>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              localStorage.removeItem(KEY_STORAGE);
              setKey("");
            }}
          >
            Đăng xuất
          </button>
        </div>
      </header>

      <div className="shop-modbar" role="tablist" aria-label="Phân hệ">
        {visibleModules.map((mod) => (
          <button
            key={mod.id}
            type="button"
            role="tab"
            aria-selected={activeModule === mod.id}
            className={`shop-modbar-item ${activeModule === mod.id ? "active" : ""}`}
            onClick={() => goto(mod.pages[0].id)}
          >
            {mod.label}
          </button>
        ))}
      </div>

      <div className="shop-body">
        <nav className={`shop-nav ${visibleModules.find((m) => m.id === activeModule)?.pages.length === 1 ? "shop-nav-single" : ""}`} aria-label="Điều hướng">
          {visibleModules.map((mod, index) => {
            const sectionLabel = mod.section === "operations" ? "Vận hành kinh doanh" : mod.section === "intelligence" ? "Phân tích" : mod.section === "platform" ? "Nền tảng" : "";
            const showSection = Boolean(sectionLabel) && visibleModules[index - 1]?.section !== mod.section;
            return (
            <div key={mod.id} className={`shop-nav-block ${mod.section === "primary" ? "shop-nav-block-primary" : ""}`}>
              {showSection && <div className="shop-nav-section">{sectionLabel}</div>}
            <div className={`shop-nav-group ${activeModule === mod.id ? "shop-nav-group-active" : ""} ${mod.section === "primary" ? "shop-nav-group-primary" : ""}`}>
              <div className="shop-nav-label">{mod.label}</div>
              {mod.pages.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-current={page === item.id ? "page" : undefined}
                  className={`shop-nav-item ${page === item.id ? "active" : ""}`}
                  onClick={() => {
                    if (item.id === "chat") {
                      sessionStorage.setItem("narna_new_chat", "1");
                      window.dispatchEvent(new Event("narna-new-chat"));
                    }
                    goto(item.id);
                  }}
                >
                  <span>{item.label}</span>
                  {(item.id === "inbox" || item.id === "sc-inbox") && ov && ov.needs_human > 0 && <span className="shop-dot">{ov.needs_human}</span>}
                  {(item.id === "orders" || item.id === "sc-orders") && ov && ov.new_orders > 0 && <span className="shop-dot">{ov.new_orders}</span>}
                </button>
              ))}
            </div>
            </div>
            );
          })}
          <div className="shop-nav-foot">
            <Link to="/privacy">Quyền riêng tư</Link> · <Link to="/terms">Điều khoản</Link> · <Link to="/data-deletion">Xóa dữ liệu</Link>
          </div>
        </nav>

        <main className={page === "chat" ? "shop-main shop-main-chat" : "shop-main"}>
          {page !== "assistant" && page !== "chat" && (
            <header className="shop-pagehead">
              <div>
                <p className="shop-kicker">{meta.module.label}</p>
                <h1>{meta.page.label}</h1>
                <p className="shop-muted">{meta.page.summary}</p>
              </div>
              <div className="shop-pagehead-actions">
                {page === "overview" && (
                  <button type="button" className="btn btn-secondary" onClick={() => goto("business")}>Xem phân tích</button>
                )}
                {page === "orders" && (
                  <button type="button" className="btn btn-secondary" onClick={() => goto("shipping")}>Vận chuyển</button>
                )}
                {(page === "inbox" || page === "social" || page === "content") && (
                  <button type="button" className="btn btn-secondary" onClick={() => goto("channels")}>Kết nối kênh</button>
                )}
              </div>
            </header>
          )}
          {overview.error && <Notice kind="error">{overview.error}</Notice>}
          {current && page === "chat" && <WorkspaceChat goto={goto} />}
          {current && page !== "chat" && ov && (
            <ShopPage
              page={page}
              section={section}
              shop={current}
              overview={ov}
              goto={goto}
              reloadOverview={reloadOverview}
              role={role}
              agentRef={params.get("agent") || ""}
              openAgent={openAgent}
              lang={lang}
            />
          )}
          {page !== "chat" && !ov && !overview.error && <p className="shop-muted">Đang tải…</p>}
        </main>
      </div>

      {assistantOpen && current && page !== "assistant" && (
        <aside className="shop-assistant-dock" aria-label="Trợ lý Nana">
          <div className="shop-assistant-dock-head">
            <strong>Trợ lý Nana</strong>
            <button type="button" className="shop-x" aria-label="Đóng trợ lý" onClick={() => setAssistantOpen(false)}>✕</button>
          </div>
          <AssistantTab shop={current} />
        </aside>
      )}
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
  if (page === "assistant") return <AssistantTab shop={shop} />;
  if (page.startsWith("sc-")) return <CommerceWorkspace shop={shop} tab={page} goto={goto} />;
  if (page === "skills") return <SkillsTab shop={shop} />;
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
  if (page === "overview") return <><OverviewTab overview={overview} goto={goto} /><ActivityCard shop={shop} goto={goto} /></>;
  if (page === "ops") return <BusinessOpsPage shop={shop} goto={goto} />;
  if (page === "tasks") return <TasksPage shop={shop} role={role} goto={goto} />;
  if (page === "command") return <CommandPage shop={shop} role={role} goto={goto} />;
  if (page === "projects") return <ProjectsPage shop={shop} />;
  if (page === "documents") return <DocumentsPage shop={shop} />;
  if (page === "team" || page === "members") return <TeamPage shop={shop} />;
  if (page === "accounts") return <AccountsPage shop={shop} goto={goto} />;
  if (page === "calendar") return <CalendarPage shop={shop} goto={goto} />;
  if (page === "social_stats") return <SocialStatsPage shop={shop} />;
  if (page === "business") return <DashboardTab shop={shop} overview={overview} goto={goto} />;
  if (page === "sales") return <SalesPage shop={shop} />;
  if (page === "marketing") return <MarketingPage shop={shop} />;
  if (page === "finance") return <FinancePage shop={shop} />;
  if (page === "customers") return <CustomersTab shop={shop} />;
  if (page === "channels") return <ChannelsTab shop={shop} goto={goto} />;
  if (page === "health") return <HealthPage shop={shop} goto={goto} />;
  if (section) return <ContentTab shop={shop} overview={overview} reloadOverview={reloadOverview} section={section} />;
  if (page === "stores") return <StoresPage currentId={shop.id} onSelect={(id) => { localStorage.setItem(SHOP_STORAGE, String(id)); window.location.assign("/shop"); }} goto={goto} />;
  if (page === "orders") return <OrdersTab shop={shop} />;
  if (page === "products") return <ProductsEditor shop={shop} />;
  if (page === "inventory") return <InventoryPage shop={shop} />;
  if (page === "shipping") return <ShippingTab shop={shop} />;
  if (page === "fulfillment") return <FulfillmentPage shop={shop} goto={goto} />;
  if (page === "ads") return <AdsTab shop={shop} overview={overview} reloadOverview={reloadOverview} goto={goto} />;
  if (page === "agents") return <><AgentsRoster shop={shop} openAgent={openAgent} goto={goto} />{role !== "staff" && <AgentsPage shop={shop} goto={goto} />}<CustomAgentsPanel shop={shop} role={role} /></>;
  if (page === "runs") return <><ActivityCard shop={shop} goto={goto} /><RunsPage shop={shop} /></>;
  if (page === "automations") return <><AutomationsPage shop={shop} goto={goto} /><AutomationRules shop={shop} /></>;
  if (page === "knowledge") return <KnowledgeTab shop={shop} />;
  if (page === "faq") return <FaqPage shop={shop} />;
  if (page === "policies") return <PoliciesPage shop={shop} />;
  if (page === "memory") return <MemoryPage shop={shop} />;
  if (page === "addons") return <AddonsTab shop={shop} />;
  if (page === "workspace") return <WorkspaceSettingsPage shop={shop} overview={overview} reloadOverview={reloadOverview} />;
  if (page === "billing") return <BillingTab shop={shop} overview={overview} reloadOverview={reloadOverview} />;
  if (page === "approvals") return <ApprovalsPage shop={shop} />;
  if (page === "security") return <SecurityPage shop={shop} />;
  return <AgentHome shop={shop} overview={overview} role={role} goto={goto} openAgent={openAgent} />;
}

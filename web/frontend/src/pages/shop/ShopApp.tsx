import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import "./shop.css";
import AddonsTab from "./AddonsTab";
import AdsTab from "./AdsTab";
import AssistantTab from "./AssistantTab";
import BillingTab from "./BillingTab";
import ChannelsTab from "./ChannelsTab";
import CommerceWorkspace, { COMMERCE_TABS } from "./CommerceWorkspace";
import WorkspaceHome from "./WorkspaceHome";
import ContentTab from "./ContentTab";
import CustomersTab from "./CustomersTab";
import DashboardTab from "./DashboardTab";
import KnowledgeTab from "./KnowledgeTab";
import OrdersTab from "./OrdersTab";
import OverviewTab from "./OverviewTab";
import ShippingTab from "./shipping/ShippingTab";
import SkillsTab from "./SkillsTab";
import { loginWithPassword, requestRecovery, signupAccount } from "../../api";
import { api, getKey, KEY_STORAGE, SHOP_STORAGE, type Overview, type Preset, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

const TAB_EN: Record<string, string> = {
  home: "Home", assistant: "Assistant", skills: "Skills", overview: "Overview", business: "Business",
  customers: "Customers", channels: "Channels", content: "Content", orders: "Orders", shipping: "Shipping",
  ads: "Ads", knowledge: "Knowledge", addons: "Add-ons", billing: "Billing",
  "sc-overview": "Sales overview", "sc-command": "Command", "sc-accounts": "Social accounts",
  "sc-studio": "Content studio", "sc-calendar": "Calendar", "sc-inbox": "Inbox", "sc-listening": "Listening",
  "sc-campaigns": "Campaigns", "sc-stores": "Stores", "sc-products": "Products", "sc-orders": "Orders",
  "sc-inventory": "Inventory", "sc-customers": "Customers", "sc-analytics": "Profit", "sc-agents": "Agents",
  "sc-integrations": "Integrations",
};

const TABS: [string, string, string][] = [
  ["home", "Trang chủ", "🏠"],
  ["assistant", "Trợ lý Nana", "💬"],
  ["skills", "Kỹ năng", "✨"],
  ["overview", "Tổng quan", "📊"],
  ["business", "Tổng quan kinh doanh", "📈"],
  ["customers", "Khách hàng", "👥"],
  ["channels", "Kênh bán hàng", "🔗"],
  ["content", "Page & Nội dung", "📣"],
  ["orders", "Đơn hàng", "🧾"],
  ["shipping", "Vận chuyển", "🚚"],
  ["ads", "Quảng cáo FB", "🎯"],
  ["knowledge", "Kiến thức Shop", "📚"],
  ["addons", "Tiện ích mở rộng", "🧩"],
  ["billing", "Gói dịch vụ & Thanh toán", "💳"],
];

type LoginMode = "signup" | "login" | "magic" | "key";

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
    <div className="shop-center shop-auth">
      <div className="shop-auth-brand">
        <span className="shop-logo" aria-hidden>N</span>
        <div>
          <strong>Nana Shop</strong>
          <small>Trợ lý AI bán hàng cho shop online</small>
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
  );
}

export default function ShopApp() {
  const [key, setKey] = useState(getKey());
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") || "home";
  const [lang, setLang] = useState<"vi" | "en">(() => (localStorage.getItem("narna_lang") === "en" ? "en" : "vi"));
  const labelOf = (key: string, fallback: string) => (lang === "en" ? TAB_EN[key] || fallback : fallback);
  const [shopId, setShopId] = useState<number | null>(() => Number(localStorage.getItem(SHOP_STORAGE)) || null);
  const [adding, setAdding] = useState(false);
  const [pendingName, setPendingName] = useState<string | undefined>(undefined);

  useEffect(() => {
    document.title = "Nana — Trợ lý bán hàng đa kênh";
  }, []);

  const shops = useAsync(() => (key ? api<{ shops: ShopSummary[] }>("/shops") : Promise.resolve(null)), [key]);
  const list = shops.data?.shops ?? [];
  const current = list.find((s) => s.id === shopId) ?? list[0] ?? null;
  const overview = useAsync(() => (current ? api<Overview>(`/shops/${current.id}`) : Promise.resolve(null)), [current?.id]);
  const reloadOverview = useCallback(() => overview.reload(), [overview]);

  const goto = (t: string) => setParams({ tab: t });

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
  return (
    <div className="shop-app">
      <header className="shop-topbar">
        <div className="shop-brand">
          <span className="shop-logo" aria-hidden>N</span>
          <div>
            <strong>NARNA</strong>
            <small>{lang === "en" ? "Business workspace" : "Không gian kinh doanh"}</small>
          </div>
        </div>
        <div className="shop-topbar-right">
          {ov?.mode === "mock" && <Badge tone="info">{lang === "en" ? "Trial mode" : "Chế độ thử nghiệm"}</Badge>}
          <button type="button" className="btn btn-ghost" onClick={() => {
            const next = lang === "vi" ? "en" : "vi";
            localStorage.setItem("narna_lang", next);
            setLang(next);
          }}>{lang === "vi" ? "EN" : "VI"}</button>
          <select aria-label="Chọn shop" value={current?.id} onChange={(e) => { localStorage.setItem(SHOP_STORAGE, e.target.value); setShopId(Number(e.target.value)); }}>
            {list.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
          <button type="button" className="btn btn-secondary" onClick={() => setAdding(true)}>
            + Shop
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

      <div className="shop-body">
        <nav className="shop-nav" aria-label="Điều hướng">
          {TABS.map(([k, label, icon]) => (
            <button key={k} type="button" aria-current={tab === k ? "page" : undefined} className={`shop-nav-item ${tab === k ? "active" : ""}`} onClick={() => goto(k)}>
              <span aria-hidden>{icon}</span>
              <span>{labelOf(k, label)}</span>
              {k === "content" && ov && ov.needs_human > 0 && <span className="shop-dot">{ov.needs_human}</span>}
              {k === "orders" && ov && ov.new_orders > 0 && <span className="shop-dot">{ov.new_orders}</span>}
            </button>
          ))}
          <div className="shop-nav-section">Social & Commerce</div>
          {COMMERCE_TABS.map(([k, label, icon]) => (
            <button key={k} type="button" aria-current={tab === k ? "page" : undefined} className={`shop-nav-item ${tab === k ? "active" : ""}`} onClick={() => goto(k)}>
              <span aria-hidden>{icon}</span>
              <span>{labelOf(k, label)}</span>
            </button>
          ))}
          <div className="shop-nav-foot">
            <Link to="/privacy">Quyền riêng tư</Link> · <Link to="/terms">Điều khoản</Link> · <Link to="/data-deletion">Xóa dữ liệu</Link>
          </div>
        </nav>

        <main className="shop-main">
          {overview.error && <Notice kind="error">{overview.error}</Notice>}
          {current && ov && (
            <>
              {tab === "home" && <WorkspaceHome shop={current} lang={lang} goto={goto} />}
              {tab === "assistant" && <AssistantTab shop={current} />}
              {tab === "skills" && <SkillsTab shop={current} />}
              {tab === "overview" && <OverviewTab overview={ov} goto={goto} />}
              {tab === "business" && <DashboardTab shop={current} overview={ov} goto={goto} />}
              {tab === "customers" && <CustomersTab shop={current} />}
              {tab === "channels" && <ChannelsTab shop={current} goto={goto} />}
              {tab === "content" && <ContentTab shop={current} overview={ov} reloadOverview={reloadOverview} />}
              {tab === "orders" && <OrdersTab shop={current} />}
              {tab === "shipping" && <ShippingTab shop={current} />}
              {tab === "ads" && <AdsTab shop={current} overview={ov} reloadOverview={reloadOverview} goto={goto} />}
              {tab === "knowledge" && <KnowledgeTab shop={current} />}
              {tab === "addons" && <AddonsTab shop={current} />}
              {tab === "billing" && <BillingTab shop={current} overview={ov} reloadOverview={reloadOverview} />}
              {tab.startsWith("sc-") && <CommerceWorkspace shop={current} tab={tab} goto={goto} />}
            </>
          )}
          {!ov && !overview.error && <p className="shop-muted">Đang tải…</p>}
        </main>
      </div>
    </div>
  );
}

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import "./shop.css";
import AddonsTab from "./AddonsTab";
import AdsTab from "./AdsTab";
import AssistantTab from "./AssistantTab";
import BillingTab from "./BillingTab";
import ChannelsTab from "./ChannelsTab";
import ContentTab from "./ContentTab";
import CustomersTab from "./CustomersTab";
import DashboardTab from "./DashboardTab";
import KnowledgeTab from "./KnowledgeTab";
import OrdersTab from "./OrdersTab";
import OverviewTab from "./OverviewTab";
import ShippingTab from "./shipping/ShippingTab";
import SkillsTab from "./SkillsTab";
import { api, getKey, KEY_STORAGE, SHOP_STORAGE, type Overview, type Preset, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

const TABS: [string, string, string][] = [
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

function Login({ onKey, error }: { onKey: (k: string) => void; error?: string | null }) {
  const [mode, setMode] = useState<"password" | "key">("password");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [v, setV] = useState("");
  const [busy, setBusy] = useState(false);
  const [localError, setLocalError] = useState<string | null>(null);
  const API_BASE = import.meta.env.VITE_API_URL || "";

  const saveKey = (k: string) => {
    localStorage.setItem(KEY_STORAGE, k);
    onKey(k);
  };

  const onPasswordLogin = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setLocalError(null);
    try {
      const res = await fetch(`${API_BASE}/v1/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), password }),
      });
      const text = await res.text();
      if (!res.ok) {
        let detail = text;
        try {
          detail = (JSON.parse(text) as { detail?: string }).detail || text;
        } catch {
          /* keep text */
        }
        throw new Error(detail || "Đăng nhập thất bại");
      }
      const out = JSON.parse(text) as { apiKey?: string };
      if (!out.apiKey) throw new Error("Server không trả API key");
      saveKey(out.apiKey);
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shop-center">
      <Card title="Đăng nhập Nana Shop">
        <p>
          Dashboard chủ shop (Kênh bán hàng, Đơn hàng, Vận chuyển, Kỹ năng). Chưa có tài khoản?{" "}
          <Link to="/signup">Đăng ký miễn phí</Link>.
        </p>
        {(error || localError) && <Notice kind="error">{error || localError}</Notice>}
        <div className="shop-post-actions" style={{ marginBottom: "1rem" }}>
          <button type="button" className={`btn ${mode === "password" ? "btn-primary" : "btn-secondary"}`} onClick={() => setMode("password")}>
            Email + mật khẩu
          </button>
          <button type="button" className={`btn ${mode === "key" ? "btn-primary" : "btn-secondary"}`} onClick={() => setMode("key")}>
            API key
          </button>
        </div>
        {mode === "password" ? (
          <form onSubmit={onPasswordLogin}>
            <label className="shop-field">
              <span className="shop-field-label">Email</span>
              <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="you@shop.com" />
            </label>
            <label className="shop-field">
              <span className="shop-field-label">Mật khẩu</span>
              <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
            </label>
            <button className="btn btn-primary" type="submit" disabled={busy || !email.trim() || password.length < 10}>
              {busy ? "Đang vào…" : "Vào Nana Shop"}
            </button>
          </form>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const k = v.trim();
              if (k) saveKey(k);
            }}
          >
            <label className="shop-field">
              <span className="shop-field-label">API key</span>
              <input type="password" autoComplete="off" value={v} onChange={(e) => setV(e.target.value)} placeholder="uap_live_…" />
            </label>
            <button className="btn btn-primary" type="submit" disabled={!v.trim()}>
              Vào Nana
            </button>
          </form>
        )}
      </Card>
    </div>
  );
}

function Onboarding({ onCreated, hasShops, onCancel }: { onCreated: (id: number) => void; hasShops: boolean; onCancel: () => void }) {
  const presets = useAsync(() => api<{ presets: Preset[] }>("/presets"), []);
  const [choice, setChoice] = useState("huyenco");
  const [name, setName] = useState("");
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

  return (
    <div className="shop-center">
      <Card title="Thiết lập shop của bạn">
        <p>Chọn mẫu để bắt đầu nhanh — bạn có thể sửa mọi thông tin trong «Kiến thức Shop».</p>
        {error && <Notice kind="error">{error}</Notice>}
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
        {choice === "custom" && (
          <label className="shop-field">
            <span className="shop-field-label">Tên shop</span>
            <input value={name} onChange={(e) => setName(e.target.value)} />
          </label>
        )}
        <div className="shop-post-actions">
          <button className="btn btn-primary" type="button" disabled={busy || (choice === "custom" && !name.trim())} onClick={create}>
            Tạo shop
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
  const tab = params.get("tab") || "assistant";
  const [shopId, setShopId] = useState<number | null>(() => Number(localStorage.getItem(SHOP_STORAGE)) || null);
  const [adding, setAdding] = useState(false);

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
    return <Login onKey={setKey} error={key ? shops.error : null} />;
  }
  if (shops.loading && !shops.data) return <div className="shop-center shop-muted">Đang tải…</div>;
  if (adding || list.length === 0) {
    return (
      <Onboarding
        hasShops={list.length > 0}
        onCancel={() => setAdding(false)}
        onCreated={(id) => {
          localStorage.setItem(SHOP_STORAGE, String(id));
          setShopId(id);
          setAdding(false);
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
            <strong>Nana</strong>
            <small>Trợ lý bán hàng đa kênh</small>
          </div>
        </div>
        <div className="shop-topbar-right">
          {ov?.mode === "mock" && <Badge tone="info">Chế độ thử nghiệm</Badge>}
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
              <span>{label}</span>
              {k === "content" && ov && ov.needs_human > 0 && <span className="shop-dot">{ov.needs_human}</span>}
              {k === "orders" && ov && ov.new_orders > 0 && <span className="shop-dot">{ov.new_orders}</span>}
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
            </>
          )}
          {!ov && !overview.error && <p className="shop-muted">Đang tải…</p>}
        </main>
      </div>
    </div>
  );
}

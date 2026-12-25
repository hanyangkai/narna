import { useState } from "react";
import { fmtTime, formatMoney, type ShopSummary } from "../shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "../ui";
import "./shipping.css";
import { sapi, SHIPMENT_TONE, type Connection, type ProviderInfo, type ShipSettings, type Shipment } from "./shippingApi";

const PICKUP_FIELDS: [string, string, string, string, string][] = [
  ["name", "Tên người liên hệ lấy hàng", "Pickup contact name", "", ""],
  ["phone", "SĐT lấy hàng", "Pickup phone", "", ""],
  ["address", "Địa chỉ (số nhà, đường)", "Address (number and street)", "", ""],
  ["province", "Tỉnh/Thành phố", "Province / city", "Ví dụ: Hà Nội", "Example: Hanoi"],
  ["ward", "Phường/Xã", "Ward", "Ví dụ: Phường Ba Đình", "Example: Ba Dinh ward"],
];

const FIELD_EN: Record<string, string> = {
  "Token API": "API token",
  "API Token": "API token",
  ShopId: "ShopId",
  "Mã đối tác (X-Client-Source)": "Partner code (X-Client-Source)",
  "Token đối tác": "Partner token",
  apiAccount: "apiAccount",
  privateKey: "privateKey",
};

const ACCESS_EN: Record<string, string> = {
  ghn: "GHN Express account. Create a token at developer.ghn.vn → Token management (OTP goes to the account phone). ShopId is in the account details. The test environment (developer.ghn.dev) uses a separate token.",
  ghtk: "A GHTK account with API access (khachhang.giaohangtietkiem.vn → Settings → API, or ghtk.vn/for-business). Needs the API token and partner code sent in the X-Client-Source header. GHTK or the partner sets the webhook callback URL.",
  viettelpost: "Needs a Partner account issued by Viettel Post. Development is partnerdev.viettelpost.vn; production is partner.viettelpost.vn. Auth uses a Token header. Orders use createOrderNlp or createOrder. The webhook is set in account configuration. This carrier is not connected yet.",
  jt: "Register a developer account at open.jtexpress.vn and finish developer verification to receive apiAccount and privateKey. Order creation is for customers who have a J&T contract. Signature: digest = base64(md5(bizContent + privateKey)), sent as UTF-8 form data. A test environment exists. This carrier is not connected yet.",
};

const WEBHOOK_HELP: Record<string, string> = {
  ghn: "developer.ghn.vn → menu tài khoản → Cấu hình Webhook → tab Order → dán URL này (hoặc để GHN gửi kèm header X-Nana-Token = đoạn sau hash=). GHN chỉ cho 1 URL webhook mỗi tài khoản.",
  ghtk: "Gửi URL này cho GHTK/đối tác kết nối để cấu hình callback trạng thái đơn (GHTK gọi kèm ?hash=… làm mã xác thực).",
};

function ConnectForm({ shop, info, onDone, lang }: { shop: ShopSummary; info: ProviderInfo; onDone: () => void; lang: Lang }) {
  const en = lang === "en";
  const [vals, setVals] = useState<Record<string, string>>({});
  const [sandbox, setSandbox] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const connect = async () => {
    setBusy(true);
    setErr(null);
    try {
      await sapi(`/shops/${shop.id}/shipping/connections/${info.key}`, {
        method: "PUT",
        json: { token: vals.token ?? "", shop_ref: vals.shop_ref ?? "", sandbox },
      });
      onDone();
    } catch (e) {
      setErr(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <p className="shop-muted">{en ? ACCESS_EN[info.key] ?? info.access_requirements : info.access_requirements}</p>
      {err && <Notice kind="error" onClose={() => setErr(null)}>{err}</Notice>}
      <div className="shop-form-grid">
        {info.credential_fields.map((f) => (
          <Field key={f.name} label={en ? FIELD_EN[f.label] ?? f.label : f.label} hint={f.secret ? (en ? "Encrypted when stored and not shown again" : "Được mã hóa khi lưu, không hiển thị lại") : undefined}>
            <input
              type={f.secret ? "password" : "text"}
              autoComplete="off"
              value={vals[f.name] ?? ""}
              onChange={(e) => setVals({ ...vals, [f.name]: e.target.value })}
            />
          </Field>
        ))}
      </div>
      {info.key === "ghn" && (
        <label className="ship-check">
          <input type="checkbox" checked={sandbox} onChange={(e) => setSandbox(e.target.checked)} />
          {en ? "GHN test environment (developer.ghn.dev — separate token)" : "Môi trường thử nghiệm GHN (developer.ghn.dev — token riêng)"}
        </label>
      )}
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy || !(vals.token ?? "").trim()} onClick={connect}>
          {en ? `Connect ${info.title}` : `Kết nối ${info.title}`}
        </button>
      </div>
    </>
  );
}

function SettingsForm({ shop, conn, onSaved, lang }: { shop: ShopSummary; conn: Connection; onSaved: () => void; lang: Lang }) {
  const en = lang === "en";
  const [s, setS] = useState<ShipSettings>(conn.settings);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const isGhn = conn.provider === "ghn";

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await sapi(`/shops/${shop.id}/shipping/connections/${conn.provider}`, { method: "PATCH", json: { settings: s } });
      setMsg({ kind: "ok", text: en ? "Shipping settings saved" : "Đã lưu cài đặt vận chuyển" });
      onSaved();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="ship-section">
      <h4>{en ? "Delivery settings" : "Cài đặt giao hàng"}</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {isGhn ? (
        <p className="shop-muted">{en ? `GHN picks up at the warehouse address registered for ShopId ${conn.shop_ref}.` : `GHN lấy hàng tại địa chỉ kho đã đăng ký cho ShopId ${conn.shop_ref} trên GHN.`}</p>
      ) : (
        <div className="shop-form-grid">
          {PICKUP_FIELDS.map(([k, vi, eng, hintVi, hintEn]) => (
            <Field key={k} label={en ? eng : vi} hint={(en ? hintEn : hintVi) || undefined}>
              <input value={s.pickup[k] ?? ""} onChange={(e) => setS({ ...s, pickup: { ...s.pickup, [k]: e.target.value } })} />
            </Field>
          ))}
          <Field label={en ? "GHTK pickup warehouse ID (optional)" : "ID kho lấy hàng GHTK (tùy chọn)"} hint={en ? "When present, GHTK prefers this warehouse" : "Nếu có, GHTK ưu tiên dùng kho này"}>
            <input value={s.pickup.address_id ?? ""} onChange={(e) => setS({ ...s, pickup: { ...s.pickup, address_id: e.target.value } })} />
          </Field>
        </div>
      )}
      <div className="shop-form-grid">
        <Field label={en ? "Default weight per item (grams)" : "Khối lượng mặc định mỗi sản phẩm (gram)"}>
          <input type="number" min={1} max={50000} value={s.default_item_weight_g} onChange={(e) => setS({ ...s, default_item_weight_g: Number(e.target.value) })} />
        </Field>
        <Field label={en ? "Who pays shipping?" : "Ai trả phí ship?"}>
          <select value={s.payer} onChange={(e) => setS({ ...s, payer: e.target.value as ShipSettings["payer"] })}>
            <option value="buyer">{en ? "Buyer pays on delivery" : "Người nhận trả (thu thêm khi giao)"}</option>
            <option value="shop">{en ? "Shop pays (free shipping)" : "Shop trả (freeship)"}</option>
          </select>
        </Field>
        {isGhn ? (
          <Field label={en ? "May the customer inspect the parcel?" : "Cho khách xem hàng?"}>
            <select value={s.required_note} onChange={(e) => setS({ ...s, required_note: e.target.value })}>
              <option value="CHOXEMHANGKHONGTHU">{en ? "Inspect, do not try on" : "Cho xem hàng, không cho thử"}</option>
              <option value="CHOTHUHANG">{en ? "Inspect and try on" : "Cho xem và thử hàng"}</option>
              <option value="KHONGCHOXEMHANG">{en ? "Do not allow inspection" : "Không cho xem hàng"}</option>
            </select>
          </Field>
        ) : (
          <Field label={en ? "Transport method" : "Phương thức vận chuyển"}>
            <select value={s.transport} onChange={(e) => setS({ ...s, transport: e.target.value as ShipSettings["transport"] })}>
              <option value="road">{en ? "Road" : "Đường bộ"}</option>
              <option value="fly">{en ? "Air" : "Đường bay"}</option>
            </select>
          </Field>
        )}
      </div>
      <label className="ship-check">
        <input type="checkbox" checked={s.insure} onChange={(e) => setS({ ...s, insure: e.target.checked })} />
        {en ? "Declare the order value (insurance fee applies, covered if the parcel is lost)" : "Khai giá bằng giá trị đơn hàng (tính phí bảo hiểm, được bồi thường khi mất hàng)"}
      </label>
      <label className="ship-check">
        <input type="checkbox" checked={s.auto_notify} onChange={(e) => setS({ ...s, auto_notify: e.target.checked })} />
        {en ? "Message the customer on Messenger when status changes (only within 24 hours; otherwise draft only)" : "Tự động nhắn khách qua Messenger khi trạng thái đổi (chỉ khi còn trong 24 giờ; ngoài ra chỉ soạn nháp)"}
      </label>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={save}>
          {en ? "Save settings" : "Lưu cài đặt"}
        </button>
      </div>
    </div>
  );
}

function ConnectedCard({ shop, conn, reload, lang }: { shop: ShopSummary; conn: Connection; reload: () => void; lang: Lang }) {
  const en = lang === "en";
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [showUrl, setShowUrl] = useState(false);
  const base = `/shops/${shop.id}/shipping/connections/${conn.provider}`;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
      setMsg({ kind: "ok", text: ok });
      reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={conn.title}
      actions={conn.status === "connected" ? <Badge tone="ok">{en ? "Connected" : "Đã kết nối"}</Badge> : <Badge tone="bad">{en ? "Connection error" : "Lỗi kết nối"}</Badge>}
    >
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {conn.last_error && <Notice kind="error">{conn.last_error}</Notice>}
      <ul className="shop-list">
        <li>
          <span>Token</span>
          <code>••••••••{conn.token_last4}</code>
        </li>
        <li>
          <span>{conn.provider === "ghn" ? "ShopId" : en ? "Partner code" : "Mã đối tác"}</span>
          <code>{conn.shop_ref || "—"}</code>
        </li>
        {conn.sandbox && (
          <li>
            <span>{en ? "Environment" : "Môi trường"}</span>
            <Badge tone="warn">{en ? "Test" : "Thử nghiệm"}</Badge>
          </li>
        )}
        <li>
          <span>{en ? "Last checked" : "Kiểm tra gần nhất"}</span>
          <span>{fmtTime(conn.last_checked_at, lang)}</span>
        </li>
      </ul>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(() => sapi(`${base}/test`, { method: "POST" }), en ? "Connection is working" : "Kết nối hoạt động tốt")}>
          {en ? "Test connection" : "Kiểm tra kết nối"}
        </button>
        <button type="button" className="btn btn-secondary" onClick={() => setShowUrl(!showUrl)}>
          {showUrl ? (en ? "Hide webhook URL" : "Ẩn URL webhook") : en ? "Webhook URL (automatic status updates)" : "URL webhook (tự động cập nhật trạng thái)"}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          disabled={busy}
          onClick={() => {
            if (window.confirm(en ? `Disconnect ${conn.title}? Existing shipments stay.` : `Ngắt kết nối ${conn.title}? Các vận đơn đã tạo vẫn được giữ lại.`)) {
              run(() => sapi(base, { method: "DELETE" }), en ? "Disconnected" : "Đã ngắt kết nối");
            }
          }}
        >
          {en ? "Disconnect" : "Ngắt kết nối"}
        </button>
      </div>
      {showUrl && (
        <div className="ship-section">
          <div className="ship-url">
            <input readOnly aria-label="URL webhook" value={conn.webhook_url} onFocus={(e) => e.currentTarget.select()} />
            <button type="button" className="btn btn-secondary" onClick={() => navigator.clipboard?.writeText(conn.webhook_url)}>
              {en ? "Copy" : "Sao chép"}
            </button>
          </div>
          <p className="shop-muted">{WEBHOOK_HELP[conn.provider]}</p>
          <button
            type="button"
            className="btn btn-ghost"
            disabled={busy}
            onClick={() => run(() => sapi(`${base}/webhook/rotate`, { method: "POST" }), en ? "Secret changed. Update the new URL with the carrier." : "Đã đổi mã bí mật — hãy cập nhật URL mới ở nhà vận chuyển")}
          >
            {en ? "Rotate webhook secret" : "Đổi mã bí mật webhook"}
          </button>
        </div>
      )}
      <SettingsForm shop={shop} conn={conn} onSaved={reload} lang={lang} />
    </Card>
  );
}

function RecentShipments({ shop, lang }: { shop: ShopSummary; lang: Lang }) {
  const en = lang === "en";
  const list = useAsync(() => sapi<{ shipments: Shipment[] }>(`/shops/${shop.id}/shipments`), [shop.id]);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const sync = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await sapi<{ checked: number; changed: number; errors: unknown[] }>(`/shops/${shop.id}/shipping/sync`, { method: "POST" });
      setMsg({ kind: r.errors.length ? "error" : "ok", text: en ? `Checked ${r.checked} shipments, ${r.changed} changed${r.errors.length ? `, ${r.errors.length} errors` : ""}` : `Đã kiểm tra ${r.checked} vận đơn, ${r.changed} thay đổi${r.errors.length ? `, ${r.errors.length} lỗi` : ""}` });
      list.reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title={en ? "Recent shipments" : "Vận đơn gần đây"}
      actions={
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={sync}>
          {en ? "Sync status" : "Đồng bộ trạng thái"}
        </button>
      }
    >
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {list.data && list.data.shipments.length === 0 && <p className="shop-muted">{en ? "No shipments yet. Create one from Orders." : "Chưa có vận đơn. Tạo vận đơn từ tab Đơn hàng."}</p>}
      {list.data && list.data.shipments.length > 0 && (
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead>
              <tr>
                <th>{en ? "Order" : "Đơn"}</th>
                <th>{en ? "Carrier" : "Hãng"}</th>
                <th>{en ? "Tracking" : "Mã vận đơn"}</th>
                <th>{en ? "Status" : "Trạng thái"}</th>
                <th>{en ? "Fee" : "Phí ship"}</th>
                <th>COD</th>
                <th>{en ? "Updated" : "Cập nhật"}</th>
              </tr>
            </thead>
            <tbody>
              {list.data.shipments.map((s) => (
                <tr key={s.id}>
                  <td>#{s.order_id}</td>
                  <td>{s.provider.toUpperCase()}</td>
                  <td className="ship-code">{s.tracking_code || "—"}</td>
                  <td>
                    <Badge tone={SHIPMENT_TONE[s.status] ?? "muted"}>{s.status_label}</Badge>
                    {s.error && <div className="shop-err-text">{s.error}</div>}
                  </td>
                  <td>{formatMoney(s.fee, shop.currency || "VND", lang)}</td>
                  <td>{formatMoney(s.cod_amount, shop.currency || "VND", lang)}</td>
                  <td>{fmtTime(s.status_time ?? s.created_at, lang)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

export default function ShippingTab({ shop, lang = "en" }: { shop: ShopSummary; lang?: Lang }) {
  const en = lang === "en";
  const providers = useAsync(() => sapi<{ providers: ProviderInfo[] }>(`/shipping/providers`), []);
  const conns = useAsync(() => sapi<{ connections: Connection[] }>(`/shops/${shop.id}/shipping/connections`), [shop.id]);
  const byKey = new Map((conns.data?.connections ?? []).map((c) => [c.provider, c]));

  return (
    <div className="shop-stack">
      <Notice kind="info">
        {en ? "Connect the shop’s own GHN or GHTK account. The token is encrypted when stored. Shipping fees and COD are settled by the carrier with the shop. Nana only creates or cancels shipments and tracks status." : <>Kết nối tài khoản GHN/GHTK <strong>của chính shop</strong>: token được mã hóa khi lưu, phí ship và tiền COD do hãng đối soát trực tiếp với shop. NaNa chỉ tạo/hủy vận đơn và theo dõi trạng thái.</>}
      </Notice>
      {(providers.error || conns.error) && <Notice kind="error">{providers.error || conns.error}</Notice>}
      <div className="shop-grid shop-grid-2 ship-cards">
        {providers.data?.providers.map((p) => {
          const conn = byKey.get(p.key);
          if (conn) return <ConnectedCard key={`${conn.id}-${conn.token_last4}`} shop={shop} conn={conn} reload={conns.reload} lang={lang} />;
          return (
            <Card key={p.key} title={p.title} actions={p.implemented ? <Badge tone="muted">{en ? "Not connected" : "Chưa kết nối"}</Badge> : <Badge tone="muted">{en ? "Coming soon" : "Sắp ra mắt"}</Badge>}>
              {p.implemented ? (
                <ConnectForm shop={shop} info={p} onDone={conns.reload} lang={lang} />
              ) : (
                <>
                  <p className="shop-muted">{en ? ACCESS_EN[p.key] ?? p.access_requirements : p.access_requirements}</p>
                  <a className="shop-link" href={p.docs_url} target="_blank" rel="noreferrer">
                    {en ? "API docs" : "Tài liệu API"}
                  </a>
                </>
              )}
            </Card>
          );
        })}
      </div>
      <RecentShipments shop={shop} lang={lang} />
    </div>
  );
}

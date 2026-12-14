import { useState } from "react";
import { fmtTime, vnd, type ShopSummary } from "../shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync } from "../ui";
import "./shipping.css";
import { sapi, SHIPMENT_TONE, type Connection, type ProviderInfo, type ShipSettings, type Shipment } from "./shippingApi";

const PICKUP_FIELDS: [string, string, string][] = [
  ["name", "Tên người liên hệ lấy hàng", ""],
  ["phone", "SĐT lấy hàng", ""],
  ["address", "Địa chỉ (số nhà, đường)", ""],
  ["province", "Tỉnh/Thành phố", "Ví dụ: Hà Nội"],
  ["ward", "Phường/Xã", "Ví dụ: Phường Ba Đình"],
];

const WEBHOOK_HELP: Record<string, string> = {
  ghn: "developer.ghn.vn → menu tài khoản → Cấu hình Webhook → tab Order → dán URL này (hoặc để GHN gửi kèm header X-Nana-Token = đoạn sau hash=). GHN chỉ cho 1 URL webhook mỗi tài khoản.",
  ghtk: "Gửi URL này cho GHTK/đối tác kết nối để cấu hình callback trạng thái đơn (GHTK gọi kèm ?hash=… làm mã xác thực).",
};

function ConnectForm({ shop, info, onDone }: { shop: ShopSummary; info: ProviderInfo; onDone: () => void }) {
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
      <p className="shop-muted">{info.access_requirements}</p>
      {err && <Notice kind="error" onClose={() => setErr(null)}>{err}</Notice>}
      <div className="shop-form-grid">
        {info.credential_fields.map((f) => (
          <Field key={f.name} label={f.label} hint={f.secret ? "Được mã hóa khi lưu, không hiển thị lại" : undefined}>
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
          Môi trường thử nghiệm GHN (developer.ghn.dev — token riêng)
        </label>
      )}
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy || !(vals.token ?? "").trim()} onClick={connect}>
          Kết nối {info.title}
        </button>
      </div>
    </>
  );
}

function SettingsForm({ shop, conn, onSaved }: { shop: ShopSummary; conn: Connection; onSaved: () => void }) {
  const [s, setS] = useState<ShipSettings>(conn.settings);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const isGhn = conn.provider === "ghn";

  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await sapi(`/shops/${shop.id}/shipping/connections/${conn.provider}`, { method: "PATCH", json: { settings: s } });
      setMsg({ kind: "ok", text: "Đã lưu cài đặt vận chuyển" });
      onSaved();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="ship-section">
      <h4>Cài đặt giao hàng</h4>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {isGhn ? (
        <p className="shop-muted">GHN lấy hàng tại địa chỉ kho đã đăng ký cho ShopId {conn.shop_ref} trên GHN.</p>
      ) : (
        <div className="shop-form-grid">
          {PICKUP_FIELDS.map(([k, label, hint]) => (
            <Field key={k} label={label} hint={hint || undefined}>
              <input value={s.pickup[k] ?? ""} onChange={(e) => setS({ ...s, pickup: { ...s.pickup, [k]: e.target.value } })} />
            </Field>
          ))}
          <Field label="ID kho lấy hàng GHTK (tùy chọn)" hint="Nếu có, GHTK ưu tiên dùng kho này">
            <input value={s.pickup.address_id ?? ""} onChange={(e) => setS({ ...s, pickup: { ...s.pickup, address_id: e.target.value } })} />
          </Field>
        </div>
      )}
      <div className="shop-form-grid">
        <Field label="Khối lượng mặc định mỗi sản phẩm (gram)">
          <input type="number" min={1} max={50000} value={s.default_item_weight_g} onChange={(e) => setS({ ...s, default_item_weight_g: Number(e.target.value) })} />
        </Field>
        <Field label="Ai trả phí ship?">
          <select value={s.payer} onChange={(e) => setS({ ...s, payer: e.target.value as ShipSettings["payer"] })}>
            <option value="buyer">Người nhận trả (thu thêm khi giao)</option>
            <option value="shop">Shop trả (freeship)</option>
          </select>
        </Field>
        {isGhn ? (
          <Field label="Cho khách xem hàng?">
            <select value={s.required_note} onChange={(e) => setS({ ...s, required_note: e.target.value })}>
              <option value="CHOXEMHANGKHONGTHU">Cho xem hàng, không cho thử</option>
              <option value="CHOTHUHANG">Cho xem và thử hàng</option>
              <option value="KHONGCHOXEMHANG">Không cho xem hàng</option>
            </select>
          </Field>
        ) : (
          <Field label="Phương thức vận chuyển">
            <select value={s.transport} onChange={(e) => setS({ ...s, transport: e.target.value as ShipSettings["transport"] })}>
              <option value="road">Đường bộ</option>
              <option value="fly">Đường bay</option>
            </select>
          </Field>
        )}
      </div>
      <label className="ship-check">
        <input type="checkbox" checked={s.insure} onChange={(e) => setS({ ...s, insure: e.target.checked })} />
        Khai giá bằng giá trị đơn hàng (tính phí bảo hiểm, được bồi thường khi mất hàng)
      </label>
      <label className="ship-check">
        <input type="checkbox" checked={s.auto_notify} onChange={(e) => setS({ ...s, auto_notify: e.target.checked })} />
        Tự động nhắn khách qua Messenger khi trạng thái đổi (chỉ khi còn trong 24 giờ; ngoài ra chỉ soạn nháp)
      </label>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-primary" disabled={busy} onClick={save}>
          Lưu cài đặt
        </button>
      </div>
    </div>
  );
}

function ConnectedCard({ shop, conn, reload }: { shop: ShopSummary; conn: Connection; reload: () => void }) {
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
      actions={conn.status === "connected" ? <Badge tone="ok">Đã kết nối</Badge> : <Badge tone="bad">Lỗi kết nối</Badge>}
    >
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {conn.last_error && <Notice kind="error">{conn.last_error}</Notice>}
      <ul className="shop-list">
        <li>
          <span>Token</span>
          <code>••••••••{conn.token_last4}</code>
        </li>
        <li>
          <span>{conn.provider === "ghn" ? "ShopId" : "Mã đối tác"}</span>
          <code>{conn.shop_ref || "—"}</code>
        </li>
        {conn.sandbox && (
          <li>
            <span>Môi trường</span>
            <Badge tone="warn">Thử nghiệm</Badge>
          </li>
        )}
        <li>
          <span>Kiểm tra gần nhất</span>
          <span>{fmtTime(conn.last_checked_at)}</span>
        </li>
      </ul>
      <div className="shop-post-actions">
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => run(() => sapi(`${base}/test`, { method: "POST" }), "Kết nối hoạt động tốt")}>
          Kiểm tra kết nối
        </button>
        <button type="button" className="btn btn-secondary" onClick={() => setShowUrl(!showUrl)}>
          {showUrl ? "Ẩn URL webhook" : "URL webhook (tự động cập nhật trạng thái)"}
        </button>
        <button
          type="button"
          className="btn btn-ghost"
          disabled={busy}
          onClick={() => {
            if (window.confirm(`Ngắt kết nối ${conn.title}? Các vận đơn đã tạo vẫn được giữ lại.`)) {
              run(() => sapi(base, { method: "DELETE" }), "Đã ngắt kết nối");
            }
          }}
        >
          Ngắt kết nối
        </button>
      </div>
      {showUrl && (
        <div className="ship-section">
          <div className="ship-url">
            <input readOnly aria-label="URL webhook" value={conn.webhook_url} onFocus={(e) => e.currentTarget.select()} />
            <button type="button" className="btn btn-secondary" onClick={() => navigator.clipboard?.writeText(conn.webhook_url)}>
              Sao chép
            </button>
          </div>
          <p className="shop-muted">{WEBHOOK_HELP[conn.provider]}</p>
          <button
            type="button"
            className="btn btn-ghost"
            disabled={busy}
            onClick={() => run(() => sapi(`${base}/webhook/rotate`, { method: "POST" }), "Đã đổi mã bí mật — hãy cập nhật URL mới ở nhà vận chuyển")}
          >
            Đổi mã bí mật webhook
          </button>
        </div>
      )}
      <SettingsForm shop={shop} conn={conn} onSaved={reload} />
    </Card>
  );
}

function RecentShipments({ shop }: { shop: ShopSummary }) {
  const list = useAsync(() => sapi<{ shipments: Shipment[] }>(`/shops/${shop.id}/shipments`), [shop.id]);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const sync = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await sapi<{ checked: number; changed: number; errors: unknown[] }>(`/shops/${shop.id}/shipping/sync`, { method: "POST" });
      setMsg({ kind: r.errors.length ? "error" : "ok", text: `Đã kiểm tra ${r.checked} vận đơn, ${r.changed} thay đổi${r.errors.length ? `, ${r.errors.length} lỗi` : ""}` });
      list.reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title="Vận đơn gần đây"
      actions={
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={sync}>
          Đồng bộ trạng thái
        </button>
      }
    >
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {list.error && <Notice kind="error">{list.error}</Notice>}
      {list.data && list.data.shipments.length === 0 && <p className="shop-muted">Chưa có vận đơn. Tạo vận đơn từ tab Đơn hàng.</p>}
      {list.data && list.data.shipments.length > 0 && (
        <div className="shop-table-wrap">
          <table className="shop-table">
            <thead>
              <tr>
                <th>Đơn</th>
                <th>Hãng</th>
                <th>Mã vận đơn</th>
                <th>Trạng thái</th>
                <th>Phí ship</th>
                <th>Thu hộ (COD)</th>
                <th>Cập nhật</th>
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
                  <td>{vnd(s.fee)}</td>
                  <td>{vnd(s.cod_amount)}</td>
                  <td>{fmtTime(s.status_time ?? s.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

export default function ShippingTab({ shop }: { shop: ShopSummary }) {
  const providers = useAsync(() => sapi<{ providers: ProviderInfo[] }>(`/shipping/providers`), []);
  const conns = useAsync(() => sapi<{ connections: Connection[] }>(`/shops/${shop.id}/shipping/connections`), [shop.id]);
  const byKey = new Map((conns.data?.connections ?? []).map((c) => [c.provider, c]));

  return (
    <div className="shop-stack">
      <Notice kind="info">
        Kết nối tài khoản GHN/GHTK <strong>của chính shop</strong>: token được mã hóa khi lưu, phí ship và tiền COD do hãng đối soát trực tiếp với shop. NaNa chỉ tạo/hủy
        vận đơn và theo dõi trạng thái.
      </Notice>
      {(providers.error || conns.error) && <Notice kind="error">{providers.error || conns.error}</Notice>}
      <div className="shop-grid shop-grid-2 ship-cards">
        {providers.data?.providers.map((p) => {
          const conn = byKey.get(p.key);
          if (conn) return <ConnectedCard key={`${conn.id}-${conn.token_last4}`} shop={shop} conn={conn} reload={conns.reload} />;
          return (
            <Card key={p.key} title={p.title} actions={p.implemented ? <Badge tone="muted">Chưa kết nối</Badge> : <Badge tone="muted">Sắp ra mắt</Badge>}>
              {p.implemented ? (
                <ConnectForm shop={shop} info={p} onDone={conns.reload} />
              ) : (
                <>
                  <p className="shop-muted">{p.access_requirements}</p>
                  <a className="shop-link" href={p.docs_url} target="_blank" rel="noreferrer">
                    Tài liệu API
                  </a>
                </>
              )}
            </Card>
          );
        })}
      </div>
      <RecentShipments shop={shop} />
    </div>
  );
}

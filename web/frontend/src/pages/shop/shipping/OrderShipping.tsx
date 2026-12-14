import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";
import { fmtTime, vnd, type ShopSummary } from "../shopApi";
import { Badge, errMsg, Field, Notice, useAsync } from "../ui";
import "./shipping.css";
import {
  NOTIFY_BLOCK, sapi, ShipApiError, SHIPMENT_TONE,
  type Connection, type Quote, type Resolution, type Shipment, type Unit,
} from "./shippingApi";

type OrderLite = {
  id: number;
  customer_name: string;
  phone: string;
  address: string;
  total_amount: number;
  notes: string;
  status: string;
};

/** Latest shipment per order, newest first. */
export function useShipments(shopId: number) {
  const list = useAsync(() => sapi<{ shipments: Shipment[] }>(`/shops/${shopId}/shipments`), [shopId]);
  const byOrder = useMemo(() => {
    const m = new Map<number, Shipment>();
    for (const s of list.data?.shipments ?? []) if (!m.has(s.order_id)) m.set(s.order_id, s);
    return m;
  }, [list.data]);
  return { byOrder, reload: list.reload, error: list.error };
}

function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const h = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", h);
    return () => window.removeEventListener("keydown", h);
  }, [onClose]);
  return (
    <div className="ship-modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className="ship-modal" role="dialog" aria-modal="true" aria-label={title}>
        <div className="ship-modal-head">
          <h3>{title}</h3>
          <button type="button" className="shop-x" aria-label="Đóng" onClick={onClose}>
            ✕
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

/** Cell content for the "Vận chuyển" column of the orders table. */
export default function OrderShipping({
  shop, order, shipment, onChanged,
}: {
  shop: ShopSummary;
  order: OrderLite;
  shipment: Shipment | undefined;
  onChanged: () => void;
}) {
  const [open, setOpen] = useState<"create" | "detail" | null>(null);
  const live = shipment && shipment.status !== "failed";
  const closed = order.status === "canceled" || order.status === "completed";
  const close = () => setOpen(null);
  const changed = () => {
    onChanged();
  };

  return (
    <div className="ship-cell">
      {live ? (
        <>
          <Badge tone={SHIPMENT_TONE[shipment.status] ?? "muted"}>{shipment.status_label}</Badge>
          <span className="ship-code">
            {shipment.provider.toUpperCase()} · {shipment.tracking_code}
          </span>
          <button type="button" className="shop-link" onClick={() => setOpen("detail")}>
            Chi tiết vận đơn
          </button>
        </>
      ) : (
        <>
          {shipment?.status === "failed" && <span className="shop-err-text">Lần tạo trước lỗi: {shipment.error}</span>}
          {!closed && (
            <button type="button" className="btn btn-secondary" onClick={() => setOpen("create")}>
              Tạo vận đơn
            </button>
          )}
        </>
      )}
      {open === "create" && <CreateWaybill shop={shop} order={order} onClose={close} onCreated={() => { changed(); setOpen("detail"); }} />}
      {open === "detail" && shipment && live && <ShipmentDetail shop={shop} shipment={shipment} onClose={close} onChanged={changed} />}
    </div>
  );
}

function CreateWaybill({ shop, order, onClose, onCreated }: { shop: ShopSummary; order: OrderLite; onClose: () => void; onCreated: () => void }) {
  const conns = useAsync(() => sapi<{ connections: Connection[] }>(`/shops/${shop.id}/shipping/connections`), [shop.id]);
  const [, setParams] = useSearchParams();
  const ready = (conns.data?.connections ?? []).filter((c) => c.status === "connected");
  const [provider, setProvider] = useState("");
  const [cod, setCod] = useState<string>(String(order.total_amount));
  const [weight, setWeight] = useState("");
  const [payer, setPayer] = useState("");
  const [note, setNote] = useState(order.notes || "");
  const [res, setRes] = useState<Resolution | null>(null);
  const [provId, setProvId] = useState<number | null>(null);
  const [wardId, setWardId] = useState<number | null>(null);
  const [wardText, setWardText] = useState("");
  const [provName, setProvName] = useState("");
  const [provinces, setProvinces] = useState<Unit[]>([]);
  const [wards, setWards] = useState<Unit[]>([]);
  const [quotes, setQuotes] = useState<Quote[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const active = provider || (ready.length === 1 ? ready[0].provider : "");
  const conn = ready.find((c) => c.provider === active);
  const textOnly = res !== null && !res.master_data;

  const addressOverride = () => {
    if (!res) return undefined;
    if (textOnly) return { province: provName || res.province?.name, ward: wardText || res.ward?.name };
    return { province_id: provId ?? res.province?.id, ward_id: wardId ?? res.ward?.id };
  };
  const options = () => ({
    provider: active || undefined,
    address: addressOverride(),
    cod_amount: cod === "" ? undefined : Number(cod),
    weight_g: weight ? Number(weight) : undefined,
    payer: payer || undefined,
    note,
  });

  const applyResolution = (r: Resolution) => {
    setRes(r);
    setProvId(r.province?.id ?? null);
    setWardId(r.ward?.id ?? null);
    setProvName(r.province?.name ?? "");
    setWardText(r.ward?.name ?? "");
  };

  const normalize = async () => {
    if (!active) return;
    setErr(null);
    try {
      const r = await sapi<{ resolution: Resolution }>(`/shops/${shop.id}/shipping/address/normalize`, {
        method: "POST",
        json: { address: order.address, provider: active },
      });
      applyResolution(r.resolution);
    } catch (e) {
      setErr(errMsg(e));
    }
  };

  useEffect(() => {
    setRes(null);
    setQuotes(null);
    if (active) normalize();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active]);

  useEffect(() => {
    if (!active) return;
    sapi<{ provinces: Unit[] }>(`/shops/${shop.id}/shipping/master/provinces?provider=${active}`)
      .then((r) => setProvinces(r.provinces))
      .catch(() => setProvinces([]));
  }, [shop.id, active]);

  useEffect(() => {
    if (!active || provId == null || !res?.master_data) {
      setWards([]);
      return;
    }
    sapi<{ wards: Unit[] }>(`/shops/${shop.id}/shipping/master/wards?provider=${active}&province_id=${provId}`)
      .then((r) => setWards(r.wards))
      .catch(() => setWards([]));
  }, [shop.id, active, provId, res?.master_data]);

  const guard = async <T,>(fn: () => Promise<T>): Promise<T | undefined> => {
    setBusy(true);
    setErr(null);
    try {
      return await fn();
    } catch (e) {
      if (e instanceof ShipApiError && e.body.resolution) applyResolution(e.body.resolution as Resolution);
      setErr(errMsg(e));
      return undefined;
    } finally {
      setBusy(false);
    }
  };

  const getQuotes = () =>
    guard(async () => {
      const r = await sapi<{ quotes: Quote[]; resolution: Resolution | null }>(`/shops/${shop.id}/orders/${order.id}/shipping/quote`, { method: "POST", json: options() });
      setQuotes(r.quotes);
    });

  const create = () =>
    guard(async () => {
      await sapi(`/shops/${shop.id}/orders/${order.id}/shipments`, { method: "POST", json: options() });
      onCreated();
    });

  const wardMissing = res ? (textOnly ? !wardText.trim() : wardId == null) : true;

  return (
    <Modal title={`Tạo vận đơn cho đơn #${order.id}`} onClose={onClose}>
      {conns.loading && <p className="shop-muted">Đang tải…</p>}
      {conns.data && ready.length === 0 && (
        <Notice kind="info">
          Shop chưa kết nối nhà vận chuyển nào.{" "}
          <button type="button" className="shop-link" onClick={() => { setParams({ tab: "shipping" }); onClose(); }}>
            Mở cài đặt Vận chuyển
          </button>
        </Notice>
      )}
      {err && <Notice kind="error" onClose={() => setErr(null)}>{err}</Notice>}
      {ready.length > 0 && (
        <>
          <p>
            <strong>{order.customer_name || "(chưa có tên)"}</strong> · {order.phone}
            <br />
            <span className="shop-muted">{order.address || "(chưa có địa chỉ)"}</span>
          </p>
          {ready.length > 1 && (
            <Field label="Nhà vận chuyển">
              <select value={active} onChange={(e) => setProvider(e.target.value)}>
                <option value="">— Chọn —</option>
                {ready.map((c) => (
                  <option key={c.provider} value={c.provider}>
                    {c.title}
                  </option>
                ))}
              </select>
            </Field>
          )}

          {active && (
            <div className="ship-section">
              <h4>
                Địa chỉ nhận hàng{" "}
                {res && <Badge tone={res.status === "resolved" ? "ok" : "warn"}>{res.status === "resolved" ? "Đã chuẩn hóa" : "Cần xác nhận"}</Badge>}
              </h4>
              {res && res.legacy_district && <p className="shop-muted">Bỏ qua cấp quận/huyện cũ “{res.legacy_district}” (địa giới 2 cấp từ 01/07/2025).</p>}
              {res && (
                <div className="ship-grid">
                  <Field label="Tỉnh/Thành phố">
                    {textOnly ? (
                      <select value={provName} onChange={(e) => setProvName(e.target.value)} className={provName ? "" : "shop-missing"}>
                        <option value="">— Chọn —</option>
                        {provinces.map((p) => (
                          <option key={p.name} value={p.name}>{p.name}</option>
                        ))}
                      </select>
                    ) : (
                      <select value={provId ?? ""} onChange={(e) => { setProvId(Number(e.target.value) || null); setWardId(null); }} className={provId ? "" : "shop-missing"}>
                        <option value="">— Chọn —</option>
                        {provinces.map((p) => (
                          <option key={p.id} value={p.id ?? ""}>{p.name}</option>
                        ))}
                      </select>
                    )}
                  </Field>
                  <Field label="Phường/Xã" hint={textOnly ? "Hãng này nhận tên phường/xã dạng chữ" : undefined}>
                    {textOnly ? (
                      <>
                        <input list="ship-ward-suggest" value={wardText} onChange={(e) => setWardText(e.target.value)} className={wardText.trim() ? "" : "shop-missing"} placeholder="Ví dụ: Phường Ba Đình" />
                        <datalist id="ship-ward-suggest">
                          {res.candidates.wards.map((w) => (
                            <option key={w.name} value={w.name} />
                          ))}
                        </datalist>
                      </>
                    ) : (
                      <select value={wardId ?? ""} onChange={(e) => setWardId(Number(e.target.value) || null)} className={wardId ? "" : "shop-missing"}>
                        <option value="">— Chọn —</option>
                        {wards.map((w) => (
                          <option key={w.id} value={w.id ?? ""}>{w.name}</option>
                        ))}
                      </select>
                    )}
                  </Field>
                </div>
              )}
              {res && <p className="shop-muted">Số nhà, đường: {res.street || "—"}</p>}
            </div>
          )}

          <div className="ship-section">
            <h4>Thông tin gửi hàng</h4>
            <div className="ship-grid">
              <Field label="Tiền thu hộ COD (đ)" hint="0 nếu khách đã chuyển khoản">
                <input type="number" min={0} value={cod} onChange={(e) => setCod(e.target.value)} />
              </Field>
              <Field label="Khối lượng (gram)" hint={conn ? `Để trống: ${conn.settings.default_item_weight_g}g × số lượng` : undefined}>
                <input type="number" min={1} max={50000} value={weight} onChange={(e) => setWeight(e.target.value)} />
              </Field>
              <Field label="Ai trả phí ship?">
                <select value={payer || conn?.settings.payer || "buyer"} onChange={(e) => setPayer(e.target.value)}>
                  <option value="buyer">Người nhận trả</option>
                  <option value="shop">Shop trả (freeship)</option>
                </select>
              </Field>
              <Field label="Ghi chú cho shipper">
                <input value={note} maxLength={120} onChange={(e) => setNote(e.target.value)} />
              </Field>
            </div>
          </div>

          {quotes && (
            <table className="ship-quotes">
              <thead>
                <tr>
                  <th>Hãng</th>
                  <th>Phí ship</th>
                  <th>COD</th>
                </tr>
              </thead>
              <tbody>
                {quotes.map((q) => (
                  <tr key={q.provider}>
                    <td>{q.title}</td>
                    {q.error ? (
                      <td colSpan={2} className="shop-err-text">{q.error}</td>
                    ) : (
                      <>
                        <td>
                          <strong>{vnd(q.total_fee)}</strong>
                          {q.insurance_fee ? <span className="shop-muted"> (+ khai giá {vnd(q.insurance_fee)})</span> : null}
                          {q.deliverable === false && <div className="shop-err-text">Chưa hỗ trợ giao đến khu vực này</div>}
                        </td>
                        <td>{vnd(q.cod_amount)}</td>
                      </>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          <div className="shop-post-actions">
            <button type="button" className="btn btn-secondary" disabled={busy || !active || wardMissing} onClick={getQuotes}>
              Tính phí ship
            </button>
            <button type="button" className="btn btn-primary" disabled={busy || !active || wardMissing} onClick={create}>
              Tạo vận đơn
            </button>
            <button type="button" className="btn btn-ghost" onClick={onClose}>
              Đóng
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}

function ShipmentDetail({ shop, shipment: initial, onClose, onChanged }: { shop: ShopSummary; shipment: Shipment; onClose: () => void; onChanged: () => void }) {
  const [s, setS] = useState<Shipment>(initial);
  const [text, setText] = useState(initial.notify.draft);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    sapi<{ shipment: Shipment }>(`/shops/${shop.id}/shipments/${initial.id}`)
      .then((r) => { setS(r.shipment); setText(r.shipment.notify.draft); })
      .catch((e) => setMsg({ kind: "error", text: errMsg(e) }));
  }, [shop.id, initial.id]);

  const act = async (fn: () => Promise<{ shipment: Shipment }>, ok: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await fn();
      setS(r.shipment);
      setText(r.shipment.notify.draft);
      setMsg({ kind: "ok", text: ok });
      onChanged();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const base = `/shops/${shop.id}/shipments/${s.id}`;
  const blocked = s.notify.blocked_reason ? NOTIFY_BLOCK[s.notify.blocked_reason] ?? s.notify.blocked_reason : "";

  return (
    <Modal title={`Vận đơn đơn #${s.order_id}`} onClose={onClose}>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      <ul className="shop-list">
        <li><span>Trạng thái</span><Badge tone={SHIPMENT_TONE[s.status] ?? "muted"}>{s.status_label}</Badge></li>
        <li><span>Hãng</span><span>{s.title}</span></li>
        <li><span>Mã vận đơn</span><span className="ship-code">{s.tracking_code}</span></li>
        <li><span>Phí ship</span><span>{vnd(s.fee)} ({s.payer === "shop" ? "shop trả" : "người nhận trả"})</span></li>
        <li><span>Thu hộ COD</span><span>{vnd(s.cod_amount)}</span></li>
        {s.expected_delivery && <li><span>Dự kiến giao</span><span>{/^\d{4}-\d\d-\d\dT/.test(s.expected_delivery) ? fmtTime(s.expected_delivery) : s.expected_delivery}</span></li>}
        {s.reason && <li><span>Lý do</span><span>{s.reason}</span></li>}
        <li><span>Cập nhật lần cuối</span><span>{fmtTime(s.status_time)}</span></li>
      </ul>

      <div className="shop-post-actions">
        <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => act(async () => (await sapi<{ shipment: Shipment }>(`${base}/refresh`, { method: "POST" })), "Đã cập nhật trạng thái từ hãng")}>
          Làm mới trạng thái
        </button>
        {s.cancellable && (
          <button
            type="button"
            className="btn btn-ghost"
            disabled={busy}
            onClick={() => {
              if (window.confirm("Hủy vận đơn này? Chỉ hủy được khi hãng chưa lấy hàng.")) act(() => sapi(`${base}/cancel`, { method: "POST" }), "Đã hủy vận đơn");
            }}
          >
            Hủy vận đơn
          </button>
        )}
      </div>

      {s.events.length > 0 && (
        <div className="ship-section">
          <h4>Hành trình</h4>
          <ul className="ship-timeline">
            {[...s.events].reverse().map((e, i) => (
              <li key={i}>
                <time>{fmtTime(e.time)}</time>
                <span>{e.label || e.status}</span>
                {e.reason && <span className="shop-muted">— {e.reason}</span>}
              </li>
            ))}
          </ul>
        </div>
      )}

      {s.notify.state && (
        <div className="ship-section">
          <h4>
            Tin nhắn Messenger cho khách{" "}
            {s.notify.state === "sent" ? <Badge tone="ok">Đã gửi</Badge> : <Badge tone="info">Bản nháp</Badge>}
          </h4>
          {s.notify.state === "draft" && blocked && <Notice kind="info">{blocked}</Notice>}
          <textarea className="ship-draft" aria-label="Nội dung tin nhắn" value={text} onChange={(e) => setText(e.target.value)} />
          <div className="shop-post-actions">
            <button
              type="button"
              className="btn btn-primary"
              disabled={busy || !text.trim() || !s.notify.can_send}
              onClick={() => act(() => sapi(`${base}/notify`, { method: "POST", json: { text } }), "Đã gửi tin nhắn cho khách")}
            >
              Gửi cho khách
            </button>
            <span className="shop-muted">Soạn sẵn để chủ shop duyệt; chỉ gửi được trong 24 giờ kể từ tin nhắn cuối của khách.</span>
          </div>
        </div>
      )}
    </Modal>
  );
}

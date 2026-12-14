import { useEffect, useState } from "react";
import { api, type Knowledge, type Product, type ShopSummary } from "./shopApi";
import { Card, errMsg, Field, Notice, useAsync } from "./ui";

const POLICY_FIELDS: [keyof Knowledge, string, string][] = [
  ["opening_hours", "Giờ mở cửa", "Ví dụ: 8h–21h hằng ngày"],
  ["shipping_policy", "Vận chuyển / COD", "Phí ship, thời gian giao, có COD không"],
  ["payment_policy", "Thanh toán", "Chuyển khoản, COD, số tài khoản…"],
  ["return_policy", "Đổi trả / bảo hành", ""],
  ["buyback_policy", "Thu mua lại", ""],
  ["consignment_policy", "Ký gửi", ""],
];

const blankProduct = (): Product => ({ name: "", price: null, old_price: null, unit: "", note: "", aliases: [], combos: [], stock: null });

function Playground({ shop }: { shop: ShopSummary }) {
  const [log, setLog] = useState<{ who: "me" | "bot"; text: string; meta?: string }[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const send = async () => {
    const m = text.trim();
    if (!m) return;
    setText("");
    setBusy(true);
    setLog((l) => [...l, { who: "me", text: m }]);
    try {
      const r = await api<{ status: string; reason: string; replies: string[]; order_id: number | null }>(`/shops/${shop.id}/playground`, { method: "POST", json: { message: m } });
      const meta = r.status === "handoff" ? `Chuyển nhân viên (${r.reason})` : r.status === "paused" ? "Bot đang tạm dừng" : r.order_id ? `Đã tạo đơn #${r.order_id}` : undefined;
      setLog((l) => [...l, ...(r.replies.length ? r.replies : ["(bot không trả lời)"]).map((t) => ({ who: "bot" as const, text: t, meta }))]);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card
      title="Thử bot như một khách hàng"
      actions={
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => api(`/shops/${shop.id}/playground`, { method: "DELETE" }).then(() => setLog([])).catch((e) => setError(errMsg(e)))}
        >
          Làm mới
        </button>
      }
    >
      <p className="shop-muted">Tin nhắn thử không gửi lên Facebook.</p>
      {error && <Notice kind="error" onClose={() => setError(null)}>{error}</Notice>}
      <div className="shop-thread-log">
        {log.map((m, i) => (
          <div key={i} className={`shop-bubble shop-bubble-${m.who === "me" ? "owner" : "nana"}`}>
            <div className="shop-pre">{m.text}</div>
            {m.meta && <small>{m.meta}</small>}
          </div>
        ))}
      </div>
      <form
        className="shop-chat-input"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder="Nhắn như khách: «giá sao shop?»" aria-label="Tin nhắn thử" />
        <button className="btn btn-primary" type="submit" disabled={busy || !text.trim()}>
          Gửi
        </button>
      </form>
    </Card>
  );
}

export default function KnowledgeTab({ shop }: { shop: ShopSummary }) {
  const loaded = useAsync(() => api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`), [shop.id]);
  const [k, setK] = useState<Knowledge | null>(null);
  const [promos, setPromos] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);

  useEffect(() => {
    if (loaded.data) {
      setK(loaded.data.knowledge);
      setPromos(loaded.data.knowledge.promos.join("\n"));
    }
  }, [loaded.data]);

  if (!k) return <p className="shop-muted">{loaded.error ?? "Đang tải…"}</p>;
  const set = <K extends keyof Knowledge>(key: K, v: Knowledge[K]) => setK({ ...k, [key]: v });
  const setProduct = (i: number, patch: Partial<Product>) => set("products", k.products.map((p, j) => (j === i ? { ...p, ...patch } : p)));
  const num = (s: string): number | null => {
    const d = s.replace(/\D/g, "");
    return d ? Number(d) : null;
  };

  const save = async () => {
    setSaving(true);
    setMsg(null);
    try {
      const body = { ...k, promos: promos.split("\n").map((s) => s.trim()).filter(Boolean) };
      const out = await api<{ knowledge: Knowledge }>(`/shops/${shop.id}/knowledge`, { method: "PUT", json: { knowledge: body } });
      setK(out.knowledge);
      setMsg({ kind: "ok", text: "Đã lưu. Bot sẽ dùng kiến thức mới ngay lập tức." });
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="shop-two-col">
      <div className="shop-stack">
        {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
        <Card title="Thông tin shop">
          <div className="shop-form-grid">
            <Field label="Tên shop">
              <input value={k.shop_name} onChange={(e) => set("shop_name", e.target.value)} />
            </Field>
            <Field label="Loại hình">
              <select value={k.business_type} onChange={(e) => set("business_type", e.target.value as Knowledge["business_type"])}>
                <option value="retail">Bán lẻ (sản phẩm & giá)</option>
                <option value="service">Dịch vụ / nội dung (dẫn về website)</option>
              </select>
            </Field>
            <Field label="Website">
              <input value={k.website} onChange={(e) => set("website", e.target.value)} placeholder="https://…" />
            </Field>
            <Field label="Hotline">
              <input value={k.hotline} onChange={(e) => set("hotline", e.target.value)} />
            </Field>
            <Field label="Địa chỉ">
              <input value={k.address} onChange={(e) => set("address", e.target.value)} />
            </Field>
            <Field label="Giọng điệu" hint="Ví dụ: gọi khách là «mẹ», xưng «Bebe»">
              <input value={k.tone} onChange={(e) => set("tone", e.target.value)} />
            </Field>
          </div>
          <Field label="Giới thiệu ngắn">
            <textarea rows={3} value={k.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
          <Field label="Lời chào">
            <textarea rows={2} value={k.greeting} onChange={(e) => set("greeting", e.target.value)} />
          </Field>
        </Card>

        <Card title="Chính sách">
          <p className="shop-muted">Mục nào để trống, bot sẽ <strong>không tự trả lời</strong> mà chuyển cho nhân viên.</p>
          {POLICY_FIELDS.map(([key, label, hint]) => {
            const v = String(k[key] ?? "");
            return (
              <Field key={key} label={label} hint={v ? hint : "⚠️ Chưa có thông tin — bot sẽ chuyển nhân viên khi khách hỏi"}>
                <textarea rows={2} value={v} onChange={(e) => set(key, e.target.value as never)} className={v ? "" : "shop-missing"} />
              </Field>
            );
          })}
        </Card>

        <Card title="Sản phẩm & giá" actions={<button type="button" className="btn btn-secondary" onClick={() => set("products", [...k.products, blankProduct()])}>+ Thêm sản phẩm</button>}>
          {k.products.length === 0 && <p className="shop-muted">Chưa có sản phẩm. Bot sẽ không báo giá cho tới khi bạn thêm.</p>}
          {k.products.map((p, i) => (
            <div key={i} className="shop-product">
              <input aria-label="Tên sản phẩm" placeholder="Tên sản phẩm" value={p.name} onChange={(e) => setProduct(i, { name: e.target.value })} />
              <input aria-label="Giá bán" inputMode="numeric" placeholder="Giá (đ)" value={p.price ?? ""} onChange={(e) => setProduct(i, { price: num(e.target.value) })} />
              <input aria-label="Giá cũ" inputMode="numeric" placeholder="Giá cũ" value={p.old_price ?? ""} onChange={(e) => setProduct(i, { old_price: num(e.target.value) })} />
              <input aria-label="Ghi chú" placeholder="Ghi chú" value={p.note} onChange={(e) => setProduct(i, { note: e.target.value })} />
              <button type="button" className="shop-x" aria-label="Xóa sản phẩm" onClick={() => set("products", k.products.filter((_, j) => j !== i))}>
                ✕
              </button>
            </div>
          ))}
        </Card>

        <Card title="Khuyến mãi">
          <Field label="Mỗi dòng một chương trình">
            <textarea rows={3} value={promos} onChange={(e) => setPromos(e.target.value)} />
          </Field>
        </Card>

        <Card title="FAQ" actions={<button type="button" className="btn btn-secondary" onClick={() => set("faq", [...k.faq, { q: "", a: "" }])}>+ Thêm câu hỏi</button>}>
          {k.faq.map((f, i) => (
            <div key={i} className="shop-faq">
              <input aria-label="Câu hỏi" placeholder="Câu hỏi" value={f.q} onChange={(e) => set("faq", k.faq.map((x, j) => (j === i ? { ...x, q: e.target.value } : x)))} />
              <textarea aria-label="Trả lời" rows={2} placeholder="Trả lời" value={f.a} onChange={(e) => set("faq", k.faq.map((x, j) => (j === i ? { ...x, a: e.target.value } : x)))} />
              <button type="button" className="shop-x" aria-label="Xóa FAQ" onClick={() => set("faq", k.faq.filter((_, j) => j !== i))}>
                ✕
              </button>
            </div>
          ))}
        </Card>

        <div className="shop-savebar">
          <button type="button" className="btn btn-primary" disabled={saving} onClick={save}>
            {saving ? "Đang lưu…" : "Lưu kiến thức"}
          </button>
        </div>
      </div>
      <div className="shop-sticky">
        <Playground shop={shop} />
      </div>
    </div>
  );
}

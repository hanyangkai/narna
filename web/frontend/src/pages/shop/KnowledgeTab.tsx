import { useEffect, useState } from "react";
import { api, type Knowledge, type PageProfile, type PageProfileData, type Product, type ShopSummary } from "./shopApi";
import { Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";
import PlaygroundCard from "./PlaygroundCard";
import SetupCard, { type ShopSetup } from "./SetupCard";

const blankProduct = (): Product => ({ name: "", price: null, old_price: null, unit: "", note: "", aliases: [], combos: [], stock: null });

/** Which profile to open first: a Page waiting for the owner, else a Page with its own, else the shop's. */
export function firstProfile(pages: { id: number; profile: PageProfile }[]): number | null {
  const waiting = pages.find((p) => p.profile.source === "none" || (p.profile.has_draft && p.profile.source !== "own"));
  return (waiting ?? pages.find((p) => p.profile.source === "own"))?.id ?? null;
}

/** One business profile per Page. The shop's own form serves the channels without a Page and the Pages without a profile. */
export default function KnowledgeTab({ shop, lang = "en" }: { shop: ShopSummary; lang?: Lang }) {
  const en = lang === "en";
  const setup = useAsync(() => api<ShopSetup>(`/shops/${shop.id}/setup`), [shop.id]);
  const [picked, setPicked] = useState<number | null | undefined>(undefined);
  useEffect(() => setPicked(undefined), [shop.id]);
  if (!setup.data && !setup.error) return <p className="shop-muted">{en ? "Loading…" : "Đang tải…"}</p>;
  const pages = setup.data?.pages ?? [];
  const pagePk = picked === undefined ? firstProfile(pages) : picked;
  const page = pages.find((p) => p.id === pagePk);
  return (
    <>
      {pages.length > 0 && (
        <Card title={en ? "Whose profile?" : "Hồ sơ của ai?"}>
          <Field
            label={en ? "Profile" : "Hồ sơ"}
            hint={en ? "Each Page answers from its own profile. A Page without one uses the shared profile." : "Mỗi Page trả lời theo hồ sơ riêng. Page chưa có hồ sơ riêng thì dùng hồ sơ chung."}
          >
            <select value={pagePk ?? ""} onChange={(e) => setPicked(e.target.value ? Number(e.target.value) : null)}>
              {pages.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              <option value="">{en ? "Shared profile (Zalo, Threads and Pages without their own)" : "Hồ sơ chung (Zalo, Threads và Page chưa có hồ sơ riêng)"}</option>
            </select>
          </Field>
        </Card>
      )}
      <ProfileForm key={`${shop.id}-${pagePk ?? "shop"}`} shop={shop} lang={lang} pagePk={page ? page.id : null} pageName={page?.name ?? ""} />
    </>
  );
}

function ProfileForm({ shop, lang, pagePk, pageName }: { shop: ShopSummary; lang: Lang; pagePk: number | null; pageName: string }) {
  const en = lang === "en";
  const path = pagePk === null ? `/shops/${shop.id}/knowledge` : `/shops/${shop.id}/pages/${pagePk}/profile`;
  const loaded = useAsync(() => api<{ knowledge: Knowledge } & Partial<PageProfileData>>(path), [path]);
  const [profile, setProfile] = useState<PageProfile | null>(null);
  const [k, setK] = useState<Knowledge | null>(null);
  const [promos, setPromos] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedCount, setSavedCount] = useState(0);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const policyFields: [keyof Knowledge, string, string][] = [
    ["opening_hours", en ? "Opening hours" : "Giờ mở cửa", en ? "Example: 8:00–21:00 daily" : "Ví dụ: 8h–21h hằng ngày"],
    ["shipping_policy", en ? "Shipping / COD" : "Vận chuyển / COD", en ? "Fee, delivery time, COD or not" : "Phí ship, thời gian giao, có COD không"],
    ["payment_policy", en ? "Payment" : "Thanh toán", en ? "Transfer, COD, account number…" : "Chuyển khoản, COD, số tài khoản…"],
    ["return_policy", en ? "Returns / warranty" : "Đổi trả / bảo hành", ""],
    ["buyback_policy", en ? "Buyback" : "Thu mua lại", ""],
    ["consignment_policy", en ? "Consignment" : "Ký gửi", ""],
  ];

  const show = (data: { knowledge: Knowledge } & Partial<PageProfileData>) => {
    const next = data.draft ?? data.knowledge;
    setProfile(data.profile ?? null);
    setK(next);
    setPromos(next.promos.join("\n"));
  };
  useEffect(() => {
    if (loaded.data) show(loaded.data);
  }, [loaded.data]);
  const building = profile?.draft_status === "building";
  useEffect(() => {
    if (!building) return;
    // Give up after a minute: the owner can fill the form in or ask for the draft again.
    let left = 20;
    const timer = window.setInterval(() => {
      left -= 1;
      if (left <= 0) {
        window.clearInterval(timer);
        setProfile((p) => (p ? { ...p, draft_status: "failed" } : p));
        return;
      }
      api<PageProfileData>(path).then((out) => { if (out.profile.draft_status !== "building") show(out); }).catch(() => undefined);
    }, 3000);
    return () => window.clearInterval(timer);
  }, [building, path]);

  if (!k) return <p className="shop-muted">{loaded.error ?? (en ? "Loading…" : "Đang tải…")}</p>;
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
      show(await api<{ knowledge: Knowledge } & Partial<PageProfileData>>(path, { method: "PUT", json: { knowledge: body } }));
      setSavedCount((n) => n + 1);
      setMsg({ kind: "ok", text: en ? "Saved. The bot uses the new knowledge immediately." : "Đã lưu. Bot sẽ dùng kiến thức mới ngay lập tức." });
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setSaving(false);
    }
  };

  const act = async (method: "POST" | "DELETE", url: string, done: string) => {
    setSaving(true);
    setMsg(null);
    try {
      show(await api<PageProfileData>(url, { method }));
      setSavedCount((n) => n + 1);
      setMsg({ kind: "ok", text: done });
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setSaving(false);
    }
  };
  const inUse = !profile ? "" : profile.source === "own"
    ? (en ? "Nana answers this Page from its own confirmed profile." : "Nana đang trả lời Page này theo hồ sơ riêng đã xác nhận.")
    : profile.source === "shop"
      ? (en ? "This Page still answers from the shared profile. Saving here gives it its own." : "Page này đang dùng hồ sơ chung. Bạn lưu ở đây thì Page có hồ sơ riêng.")
      : (en ? "This Page has no confirmed profile. Nana only asks for details and calls staff." : "Page này chưa có hồ sơ được xác nhận. Nana chỉ hỏi thêm chi tiết và chuyển nhân viên.");
  const confirming = Boolean(profile && profile.has_draft);

  return (
    <div className="shop-two-col">
      <div className="shop-stack">
        {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
        {profile && (
          <Card title={en ? `Profile of ${pageName}` : `Hồ sơ của ${pageName}`}>
            <p>{inUse}</p>
            {building && <Notice kind="info">{en ? "Nana is reading the Page and its website to write a draft…" : "Nana đang đọc Page và trang web để soạn bản nháp…"}</Notice>}
            {confirming && <Notice kind="info">{en ? "The form below is a draft, not used yet. Check every price and detail, then press Confirm and use." : "Nội dung bên dưới là bản nháp, chưa được dùng. Bạn kiểm tra từng giá và thông tin rồi bấm Xác nhận và dùng."}</Notice>}
            {profile.draft_status === "failed" && <Notice kind="error">{profile.draft_note || (en ? "The draft could not be written." : "Chưa soạn được bản nháp.")}</Notice>}
            {confirming && profile.draft_note && <p className="shop-muted">{profile.draft_note}</p>}
            <div className="shop-form-row">
              <button type="button" className="btn btn-secondary" disabled={saving || building} onClick={() => void act("POST", `${path}/draft`, en ? "Draft written. Check it below." : "Đã soạn bản nháp. Bạn kiểm tra bên dưới.")}>
                {en ? "Write a draft from the Page" : "Soạn nháp từ Page"}
              </button>
              {profile.source === "own" && (
                <button type="button" className="btn btn-secondary" disabled={saving} onClick={() => { if (window.confirm(en ? "Delete this Page's own profile?" : "Xóa hồ sơ riêng của Page này?")) void act("DELETE", path, en ? "Deleted this Page's own profile." : "Đã xóa hồ sơ riêng của Page."); }}>
                  {en ? "Delete own profile" : "Xóa hồ sơ riêng"}
                </button>
              )}
            </div>
          </Card>
        )}
        <SetupCard
          key={shop.id}
          pagePk={pagePk}
          shop={shop}
          lang={lang}
          knowledge={{ ...k, promos: promos.split("\n").map((s) => s.trim()).filter(Boolean) }}
          savedCount={savedCount}
          onDraft={setK}
        />
        <Card title={pagePk === null ? (en ? "Shop details" : "Thông tin shop") : (en ? "Page details" : "Thông tin Page")}>
          <div className="shop-form-grid">
            <Field label={en ? "Name customers see" : "Tên xưng với khách"}>
              <input value={k.shop_name} onChange={(e) => set("shop_name", e.target.value)} />
            </Field>
            <Field label={en ? "Business type" : "Loại hình"}>
              <select value={k.business_type} onChange={(e) => set("business_type", e.target.value as Knowledge["business_type"])}>
                <option value="retail">{en ? "Retail (products and prices)" : "Bán lẻ (sản phẩm & giá)"}</option>
                <option value="service">{en ? "Service / content (send to website)" : "Dịch vụ / nội dung (dẫn về website)"}</option>
                <option value="creator">{en ? "Creator / personal Page" : "Nhà sáng tạo / Page cá nhân"}</option>
              </select>
            </Field>
            <Field label="Website">
              <input value={k.website} onChange={(e) => set("website", e.target.value)} placeholder="https://…" />
            </Field>
            <Field label={en ? "Hotline" : "Hotline"}>
              <input value={k.hotline} onChange={(e) => set("hotline", e.target.value)} />
            </Field>
            <Field label={en ? "Address" : "Địa chỉ"}>
              <input value={k.address} onChange={(e) => set("address", e.target.value)} />
            </Field>
            <Field label={en ? "Tone" : "Giọng điệu"} hint={en ? "Example: call the customer by name" : "Ví dụ: gọi khách là «mẹ», xưng «Bebe»"}>
              <input value={k.tone} onChange={(e) => set("tone", e.target.value)} />
            </Field>
          </div>
          <Field label={en ? "Short introduction" : "Giới thiệu ngắn"}>
            <textarea rows={3} value={k.description} onChange={(e) => set("description", e.target.value)} />
          </Field>
          <Field label={en ? "Greeting" : "Lời chào"}>
            <textarea rows={2} value={k.greeting} onChange={(e) => set("greeting", e.target.value)} />
          </Field>
          <Field
            label={en ? "Added to comment replies" : "Câu thêm vào trả lời bình luận"}
            hint={en ? "Nana answers the comment first, then adds this. It is dropped when it mentions an inbox message that did not arrive." : "Nana trả lời đúng bình luận trước, rồi thêm câu này. Nếu câu nhắc đến inbox mà tin riêng không gửi được thì Nana tự bỏ."}
          >
            <textarea rows={2} value={String(k.comment_reply_template ?? "")} onChange={(e) => set("comment_reply_template", e.target.value)} />
          </Field>
          <Field label={en ? "Message when handing over to staff" : "Câu nhắn khi chuyển nhân viên"} hint={en ? "Empty: Nana writes one that fits the question." : "Để trống thì Nana tự viết theo câu khách hỏi."}>
            <textarea rows={2} value={String(k.handoff_message ?? "")} onChange={(e) => set("handoff_message", e.target.value)} />
          </Field>
        </Card>

        <Card title={en ? "Policies" : "Chính sách"}>
          <p className="shop-muted">{en ? "If a field is empty, the bot does not answer it and hands the chat to staff." : <>Mục nào để trống, bot sẽ <strong>không tự trả lời</strong> mà chuyển cho nhân viên.</>}</p>
          {policyFields.map(([key, label, hint]) => {
            const v = String(k[key] ?? "");
            return (
              <Field key={key} label={label} hint={v ? hint : en ? "Missing. The bot will hand this question to staff." : "⚠️ Chưa có thông tin — bot sẽ chuyển nhân viên khi khách hỏi"}>
                <textarea rows={2} value={v} onChange={(e) => set(key, e.target.value as never)} className={v ? "" : "shop-missing"} />
              </Field>
            );
          })}
        </Card>

        <Card title={en ? "Products and prices" : "Sản phẩm & giá"} actions={<button type="button" className="btn btn-secondary" onClick={() => set("products", [...k.products, blankProduct()])}>{en ? "+ Add product" : "+ Thêm sản phẩm"}</button>}>
          {k.products.length === 0 && <p className="shop-muted">{en ? "No products yet. The bot will not quote a price until you add one." : "Chưa có sản phẩm. Bot sẽ không báo giá cho tới khi bạn thêm."}</p>}
          {k.products.map((p, i) => (
            <div key={i} className="shop-product">
              <input aria-label={en ? "Product name" : "Tên sản phẩm"} placeholder={en ? "Product name" : "Tên sản phẩm"} value={p.name} onChange={(e) => setProduct(i, { name: e.target.value })} />
              <input aria-label={en ? "Price" : "Giá bán"} inputMode="numeric" placeholder={en ? "Price" : "Giá (đ)"} value={p.price ?? ""} onChange={(e) => setProduct(i, { price: num(e.target.value) })} />
              <input aria-label={en ? "Old price" : "Giá cũ"} inputMode="numeric" placeholder={en ? "Old price" : "Giá cũ"} value={p.old_price ?? ""} onChange={(e) => setProduct(i, { old_price: num(e.target.value) })} />
              <input aria-label={en ? "Note" : "Ghi chú"} placeholder={en ? "Note" : "Ghi chú"} value={p.note} onChange={(e) => setProduct(i, { note: e.target.value })} />
              <button type="button" className="shop-x" aria-label={en ? "Delete product" : "Xóa sản phẩm"} onClick={() => set("products", k.products.filter((_, j) => j !== i))}>
                ✕
              </button>
            </div>
          ))}
        </Card>

        <Card title={en ? "Promotions" : "Khuyến mãi"}>
          <Field label={en ? "One promotion per line" : "Mỗi dòng một chương trình"}>
            <textarea rows={3} value={promos} onChange={(e) => setPromos(e.target.value)} />
          </Field>
        </Card>

        <Card title="FAQ" actions={<button type="button" className="btn btn-secondary" onClick={() => set("faq", [...k.faq, { q: "", a: "" }])}>{en ? "+ Add question" : "+ Thêm câu hỏi"}</button>}>
          {k.faq.map((f, i) => (
            <div key={i} className="shop-faq">
              <input aria-label={en ? "Question" : "Câu hỏi"} placeholder={en ? "Question" : "Câu hỏi"} value={f.q} onChange={(e) => set("faq", k.faq.map((x, j) => (j === i ? { ...x, q: e.target.value } : x)))} />
              <textarea aria-label={en ? "Answer" : "Trả lời"} rows={2} placeholder={en ? "Answer" : "Trả lời"} value={f.a} onChange={(e) => set("faq", k.faq.map((x, j) => (j === i ? { ...x, a: e.target.value } : x)))} />
              <button type="button" className="shop-x" aria-label={en ? "Delete FAQ" : "Xóa FAQ"} onClick={() => set("faq", k.faq.filter((_, j) => j !== i))}>
                ✕
              </button>
            </div>
          ))}
        </Card>

        <div className="shop-savebar">
          <button type="button" className="btn btn-primary" disabled={saving || building} onClick={save}>
            {saving ? (en ? "Saving…" : "Đang lưu…") : confirming || profile?.source === "none" ? (en ? "Confirm and use" : "Xác nhận và dùng") : en ? "Save knowledge" : "Lưu kiến thức"}
          </button>
        </div>
      </div>
      <div className="shop-sticky">
        <PlaygroundCard shop={shop} lang={lang} pagePk={pagePk} pageName={pageName} />
      </div>
    </div>
  );
}

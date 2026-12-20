import { useEffect, useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync, type Lang } from "./ui";

type Skill = {
  key: string;
  name: string;
  agent: string;
  trigger: string;
  inputs: string[];
  steps: string[];
  tools: string[];
  enabled: boolean;
  templates: Record<string, string>;
};

type Payload = {
  agents: { key: string; name: string; skills: string[] }[];
  connectors: string[];
  skills: Skill[];
};

const TOOL_LABEL: Record<string, [string, string]> = {
  orders: ["Đơn hàng", "Orders"],
  crm: ["CRM", "CRM"],
  shipping: ["Vận chuyển", "Shipping"],
  vietqr: ["VietQR", "VietQR"],
};

const TEMPLATE_DEFAULT_EN: Record<string, string> = {
  "Dạ {product} bên em còn hàng, giá {price}. Mình lấy mấy {unit} ạ?": "{product} is in stock at {price}. How many {unit} would you like?",
  "Dạ em chốt đơn {summary} cho {name}, giao {address}. Tổng {total}.": "Order {summary} for {name}, delivery to {address}. Total {total}.",
  "Mình chuyển khoản giúp em qua VietQR: {vietqr_url} (nội dung {ref}).": "Please pay by VietQR: {vietqr_url} (reference {ref}).",
  "Dạ mình cho em xin {missing} để em tư vấn và chốt đơn ạ.": "Please send {missing} so I can advise and close the order.",
  "Dạ em chưa có thông tin này trong kịch bản shop, để em hỏi chủ shop ạ.": "This is not in the shop script yet. I will ask the shop owner.",
  "Dạ đơn #{order_id} ({status_label}) của {name}. Vận chuyển {carrier} mã {tracking}: {shipping_status}.": "Order #{order_id} ({status_label}) for {name}. Shipping {carrier} {tracking}: {shipping_status}.",
  "Dạ em chưa thấy đơn nào khớp. Mình gửi lại số điện thoại hoặc mã đơn giúp em nhé.": "I could not find a matching order. Please send the phone number or order id again.",
  "Dạ shop hỗ trợ đổi trả trong {days} ngày nếu hàng còn nguyên. Đơn #{order_id} của {name} em ghi nhận: {reason}.": "The shop accepts returns within {days} days if the item is unused. I recorded order #{order_id} for {name}: {reason}.",
  "Dạ mình gửi giúp em mã đơn hoặc số điện thoại để em kiểm tra đổi trả ạ.": "Please send the order id or phone number so I can check the return.",
  "Dạ {name} ơi, mình còn cần em hỗ trợ {summary} không ạ?": "{name}, do you still need help with {summary}?",
  "Dạ hiện không có hội thoại nào khách nhắn xong rồi im.": "No conversation is waiting after the customer's last message.",
  "Dạ {name} ơi, lần trước mình mua {product}. Đợt này shop còn hàng, mình lấy thêm không ạ? Chuyển khoản: {vietqr_url}.": "{name}, last time you bought {product}. The shop still has stock. Would you like more? Pay by VietQR: {vietqr_url}.",
  "Dạ chưa có khách nào đã hoàn thành đơn để chăm lại.": "No customer has a completed order to follow up yet.",
};

const TEMPLATE_LABEL: Record<string, [string, string]> = {
  consult: ["Tư vấn", "Consult"],
  close: ["Chốt đơn", "Close order"],
  payment: ["VietQR", "VietQR"],
  need_info: ["Thiếu thông tin", "Missing information"],
  answer: ["Trả lời đúng kịch bản", "Scripted answer"],
  unknown: ["Không có trong kịch bản", "Not in the script"],
  status: ["Trạng thái đơn", "Order status"],
  missing: ["Không thấy đơn", "Order not found"],
  policy: ["Đổi trả", "Returns"],
  need_order: ["Cần mã đơn", "Order id needed"],
  followup: ["Nhắc hội thoại", "Follow up"],
  none: ["Không có việc", "Nothing to do"],
  reengage: ["Chăm lại khách cũ", "Re-engage past customers"],
};

export default function SkillsTab({ shop, lang = "vi" }: { shop: ShopSummary; lang?: Lang }) {
  const en = lang === "en";
  const label = (pair: [string, string] | undefined, fallback: string) => (pair ? (en ? pair[1] : pair[0]) : fallback);
  const data = useAsync(() => api<Payload>(`/shops/${shop.id}/skills?lang=${lang}`), [shop.id, lang]);
  const [drafts, setDrafts] = useState<Record<string, Record<string, string>>>({});
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [sample, setSample] = useState(en ? "How much is the XXL item?" : "Tã quần size XXL giá bao nhiêu?");
  const [preview, setPreview] = useState("");

  useEffect(() => {
    const next: Record<string, Record<string, string>> = {};
    for (const skill of data.data?.skills ?? []) next[skill.key] = { ...skill.templates };
    setDrafts(next);
  }, [data.data]);

  const save = async (skill: Skill, enabled: boolean) => {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/shops/${shop.id}/skills/${skill.key}`, {
        method: "PUT",
        json: { enabled, templates: drafts[skill.key] ?? skill.templates },
      });
      setMsg({ kind: "ok", text: enabled ? (en ? `Enabled “${skill.name}”` : `Đã bật «${skill.name}»`) : en ? `Turned off “${skill.name}”` : `Đã tắt «${skill.name}»` });
      data.reload();
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const trySkill = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const out = await api<{ matched: boolean; name: string; replies: string[] }>(`/shops/${shop.id}/skills/run`, {
        method: "POST",
        json: { text: sample, lang },
      });
      setPreview(out.matched ? `${out.name}: ${out.replies.join(" ")}` : en ? "No enabled skill matches this message." : "Không có kỹ năng nào đang bật khớp câu này.");
    } catch (e) {
      setMsg({ kind: "error", text: errMsg(e) });
    } finally {
      setBusy(false);
    }
  };

  const skills = data.data?.skills ?? [];
  const connectors = data.data?.connectors ?? [];
  return (
    <div className="shop-stack">
      <Notice kind="info">
        {en
          ? "Nana skills for sales and care use orders, CRM, shipping, and VietQR. The agent uses whichever channels the shop has connected."
          : "Kỹ năng của Nana (bán hàng và chăm sóc) dùng đơn, CRM, vận chuyển và VietQR. Kênh nào shop đang bật thì agent dùng kênh đó — kỹ năng không gắn với một sàn."}
        {connectors.length ? (en ? ` Connected: ${connectors.join(", ")}.` : ` Đang bật: ${connectors.join(", ")}.`) : en ? " No channel is connected." : " Chưa kết nối kênh nào."}
      </Notice>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <Card title={en ? "Try a customer message" : "Thử câu khách nhắn"}>
        <div className="shop-chat-input">
          <input value={sample} onChange={(e) => setSample(e.target.value)} aria-label={en ? "Skill test message" : "Tin nhắn thử kỹ năng"} />
          <button type="button" className="btn btn-secondary" disabled={busy || !sample.trim()} onClick={trySkill}>
            {en ? "Run" : "Chạy"}
          </button>
        </div>
        {preview && <p>{preview}</p>}
      </Card>
      {(data.data?.agents ?? []).map((agent) => (
        <div key={agent.key} className="shop-stack">
          <h3>{agent.name}</h3>
          {agent.skills.map((key) => {
            const skill = skills.find((s) => s.key === key);
            if (!skill) return null;
            const draft = drafts[skill.key] ?? skill.templates;
            const shown = (name: string) => {
              const value = draft[name] ?? "";
              return en && TEMPLATE_DEFAULT_EN[value] ? TEMPLATE_DEFAULT_EN[value] : value;
            };
            return (
              <Card
                key={skill.key}
                title={skill.name}
                actions={skill.enabled ? <Badge tone="ok">{en ? "On" : "Đang bật"}</Badge> : <Badge tone="muted">{en ? "Off" : "Đang tắt"}</Badge>}
              >
                <p>{skill.trigger}</p>
                <p className="shop-muted">{en ? "Inputs: " : "Đầu vào: "}{skill.inputs.join(" · ")}</p>
                <p className="shop-muted">
                  {en ? "Tools: " : "Công cụ: "}{skill.tools.length ? skill.tools.map((tool) => label(TOOL_LABEL[tool], tool)).join(", ") : en ? "shop script only" : "chỉ kịch bản shop"}
                </p>
                <ol className="shop-ticks">
                  {skill.steps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ol>
                {Object.keys(skill.templates).map((name) => (
                  <Field key={name} label={label(TEMPLATE_LABEL[name], name)}>
                    <textarea
                      rows={2}
                      value={shown(name)}
                      onChange={(e) => setDrafts({ ...drafts, [skill.key]: { ...draft, [name]: e.target.value } })}
                    />
                  </Field>
                ))}
                <div className="shop-post-actions">
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => save(skill, true)}>
                    {en ? (skill.enabled ? "Save templates" : "Save and enable") : `Lưu mẫu${skill.enabled ? "" : " và bật"}`}
                  </button>
                  {skill.enabled && (
                    <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => save(skill, false)}>
                      {en ? "Turn off" : "Tắt"}
                    </button>
                  )}
                </div>
              </Card>
            );
          })}
        </div>
      ))}
    </div>
  );
}

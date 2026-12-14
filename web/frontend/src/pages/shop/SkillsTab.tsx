import { useEffect, useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Field, Notice, useAsync } from "./ui";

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

const TOOL_LABEL: Record<string, string> = {
  orders: "Đơn hàng",
  crm: "CRM",
  shipping: "Vận chuyển",
  vietqr: "VietQR",
};

const TEMPLATE_LABEL: Record<string, string> = {
  consult: "Tư vấn",
  close: "Chốt đơn",
  payment: "VietQR",
  need_info: "Thiếu thông tin",
  answer: "Trả lời đúng kịch bản",
  unknown: "Không có trong kịch bản",
  status: "Trạng thái đơn",
  missing: "Không thấy đơn",
  policy: "Đổi trả",
  need_order: "Cần mã đơn",
  followup: "Nhắc hội thoại",
  none: "Không có việc",
  reengage: "Chăm lại khách cũ",
};

export default function SkillsTab({ shop }: { shop: ShopSummary }) {
  const data = useAsync(() => api<Payload>(`/shops/${shop.id}/skills`), [shop.id]);
  const [drafts, setDrafts] = useState<Record<string, Record<string, string>>>({});
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [sample, setSample] = useState("Tã quần size XXL giá bao nhiêu?");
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
      setMsg({ kind: "ok", text: enabled ? `Đã bật «${skill.name}»` : `Đã tắt «${skill.name}»` });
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
        json: { text: sample },
      });
      setPreview(out.matched ? `${out.name}: ${out.replies.join(" ")}` : "Không có kỹ năng nào đang bật khớp câu này.");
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
        Kỹ năng của Nana (bán hàng và chăm sóc) dùng đơn, CRM, vận chuyển và VietQR. Kênh nào shop đang bật thì agent dùng kênh đó — kỹ năng không gắn với một sàn.
        {connectors.length ? ` Đang bật: ${connectors.join(", ")}.` : " Chưa kết nối kênh nào."}
      </Notice>
      {msg && <Notice kind={msg.kind} onClose={() => setMsg(null)}>{msg.text}</Notice>}
      {data.error && <Notice kind="error">{data.error}</Notice>}
      <Card title="Thử câu khách nhắn">
        <div className="shop-chat-input">
          <input value={sample} onChange={(e) => setSample(e.target.value)} aria-label="Tin nhắn thử kỹ năng" />
          <button type="button" className="btn btn-secondary" disabled={busy || !sample.trim()} onClick={trySkill}>
            Chạy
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
            return (
              <Card
                key={skill.key}
                title={skill.name}
                actions={skill.enabled ? <Badge tone="ok">Đang bật</Badge> : <Badge tone="muted">Đang tắt</Badge>}
              >
                <p>{skill.trigger}</p>
                <p className="shop-muted">Đầu vào: {skill.inputs.join(" · ")}</p>
                <p className="shop-muted">
                  Công cụ: {skill.tools.length ? skill.tools.map((t) => TOOL_LABEL[t] ?? t).join(", ") : "chỉ kịch bản shop"}
                </p>
                <ol className="shop-ticks">
                  {skill.steps.map((step) => (
                    <li key={step}>{step}</li>
                  ))}
                </ol>
                {Object.keys(skill.templates).map((name) => (
                  <Field key={name} label={TEMPLATE_LABEL[name] ?? name}>
                    <textarea
                      rows={2}
                      value={draft[name] ?? ""}
                      onChange={(e) => setDrafts({ ...drafts, [skill.key]: { ...draft, [name]: e.target.value } })}
                    />
                  </Field>
                ))}
                <div className="shop-post-actions">
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => save(skill, true)}>
                    Lưu mẫu{skill.enabled ? "" : " và bật"}
                  </button>
                  {skill.enabled && (
                    <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => save(skill, false)}>
                      Tắt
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

import { useEffect, useMemo, useState } from "react";
import {
  askNarna,
  installAgentTemplate,
  listAgentSkills,
  listAgentTemplates,
  type AgentTemplate,
} from "../../api";
import { api, type ShopSummary } from "./shopApi";
import { Card, errMsg, Notice } from "./ui";

type Goto = (tab: string, extra?: Record<string, string>) => void;

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function installedId(skills: Array<{ skillId: string; name: string; tags?: string[] }>, template: AgentTemplate) {
  const hit = skills.find(
    (skill) =>
      skill.name === template.name ||
      (skill.tags || []).includes(`template:${template.templateId}`),
  );
  return hit?.skillId || "";
}

export function HelperAgentsPage({ shop, goto }: { shop: ShopSummary; goto: Goto }) {
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string; tags?: string[] }>>([]);
  const [selected, setSelected] = useState("");
  const [mission, setMission] = useState("");
  const [answer, setAnswer] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const reload = () => {
    listAgentTemplates().then(setTemplates).catch((e) => setError(errMsg(e)));
    listAgentSkills(apiKey()).then(setSkills).catch(() => setSkills([]));
  };
  useEffect(reload, []);

  const current = templates.find((row) => row.templateId === selected) || templates[0];
  const hired = current ? installedId(skills, current) : "";
  const groups = useMemo(() => {
    const map = new Map<string, AgentTemplate[]>();
    for (const row of templates) {
      const list = map.get(row.category) || [];
      list.push(row);
      map.set(row.category, list);
    }
    return [...map.entries()];
  }, [templates]);

  const hire = async (template: AgentTemplate) => {
    setBusy(true);
    setError(null);
    try {
      const out = await installAgentTemplate(template.templateId, apiKey());
      setSelected(template.templateId);
      setNote(out.created ? `Đã thuê ${template.name}.` : `${template.name} đã có trong workspace.`);
      reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const assign = async () => {
    if (!current || !mission.trim()) return;
    setBusy(true);
    setError(null);
    setAnswer("");
    try {
      let skillId = hired;
      if (!skillId) {
        const out = await installAgentTemplate(current.templateId, apiKey());
        skillId = out.skill.skillId;
        reload();
      }
      await api(`/shops/${shop.id}/tasks`, {
        method: "POST",
        json: {
          title: `${current.name}: ${mission.trim()}`.slice(0, 80),
          detail: mission.trim(),
        },
      });
      const result = await askNarna(mission.trim(), { apiKey: apiKey(), skillId });
      setAnswer(result.answer || "Agent đã nhận việc.");
      setNote(`Đã giao việc cho ${current.name}. Hành động bên ngoài vẫn chờ duyệt.`);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="shop-stack">
      {error && <Notice kind="error">{error}</Notice>}
      {note && <Notice kind="ok">{note}</Notice>}
      <Card title="Agent phụ đang chạy cùng công ty AI và mạng xã hội">
        <p className="shop-muted">
          Mỗi agent là một vai trò chuyên môn thật: nghiên cứu, nội dung, bán hàng, chăm sóc, phân tích. Workspace đã gắn sẵn toàn bộ mẫu vai trò khi bạn mở app — chọn và giao việc là dùng được. Giao việc sẽ tạo việc shop và chạy agent đó.
        </p>
        <div className="shop-pagehead-actions">
          <button type="button" className="btn btn-secondary" onClick={() => goto("company_command")}>Công ty AI</button>
          <button type="button" className="btn btn-secondary" onClick={() => goto("social")}>Mạng xã hội</button>
        </div>
      </Card>
      {groups.map(([category, rows]) => (
        <Card key={category} title={category}>
          <div className="shop-agent-grid">
            {rows.map((row) => {
              const on = Boolean(installedId(skills, row));
              return (
                <article key={row.templateId} className={`shop-agent-card ${selected === row.templateId || (!selected && current?.templateId === row.templateId) ? "shop-agent-card-on" : ""}`}>
                  <strong>{row.name}</strong>
                  <p className="shop-muted">{row.summary}</p>
                  <button type="button" className="btn btn-secondary" onClick={() => setSelected(row.templateId)}>
                    {selected === row.templateId ? "Đang chọn" : "Chọn"}
                  </button>
                  <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void hire(row)}>
                    {on ? "Đã thuê" : "Thuê agent"}
                  </button>
                </article>
              );
            })}
          </div>
        </Card>
      ))}
      {current && (
        <Card title={`Giao việc cho ${current.name}`}>
          <textarea aria-label="Việc giao cho agent phụ" rows={3} value={mission} onChange={(e) => setMission(e.target.value)} placeholder="Việc cần agent này làm" />
          <button type="button" className="btn btn-primary" disabled={busy || !mission.trim()} onClick={() => void assign()}>
            {busy ? "Đang chạy…" : "Giao việc"}
          </button>
          {answer && <p>{answer}</p>}
        </Card>
      )}
    </div>
  );
}

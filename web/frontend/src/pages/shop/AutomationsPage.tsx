import { useState } from "react";
import { api, type ShopSummary } from "./shopApi";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Skill = {
  key: string;
  name: string;
  agent: string;
  trigger: string;
  enabled: boolean;
  steps: string[];
};

type Payload = {
  agents: { key: string; name: string; skills: string[] }[];
  skills: Skill[];
};

export default function AutomationsPage({ shop, goto }: { shop: ShopSummary; goto: (tab: string) => void }) {
  const data = useAsync(() => api<Payload>(`/shops/${shop.id}/skills`), [shop.id]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const toggle = async (skill: Skill) => {
    setBusy(skill.key);
    setError(null);
    try {
      await api(`/shops/${shop.id}/skills/${skill.key}`, { method: "PUT", json: { enabled: !skill.enabled } });
      data.reload();
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="shop-stack">
      <Card
        title="Tự động hóa theo tin nhắn"
        actions={
          <button type="button" className="btn btn-secondary" onClick={() => goto("skills")}>
            Chỉnh mẫu câu
          </button>
        }
      >
        <p className="shop-muted">
          Hệ thống hiện có chạy kỹ năng khi tin nhắn khách khớp điều kiện. Chưa có trình dựng workflow trực quan, lịch tùy ý hay điều kiện nhiều bước.
        </p>
        {error && <Notice kind="error">{error}</Notice>}
        {data.error && <Notice kind="error">{data.error}</Notice>}
        {data.loading && !data.data && <p className="shop-muted">Đang tải…</p>}
        <div className="shop-services">
          {data.data?.skills.map((skill) => (
            <div key={skill.key} className="shop-service">
              <div className="shop-service-top">
                <strong>{skill.name}</strong>
                <Badge tone={skill.enabled ? "ok" : "muted"}>{skill.enabled ? "Đang bật" : "Đang tắt"}</Badge>
              </div>
              <p>{skill.trigger}</p>
              <p className="shop-muted">{skill.steps.join(" → ")}</p>
              <button type="button" className="btn btn-secondary" disabled={busy === skill.key} onClick={() => toggle(skill)}>
                {skill.enabled ? "Tắt" : "Bật"}
              </button>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

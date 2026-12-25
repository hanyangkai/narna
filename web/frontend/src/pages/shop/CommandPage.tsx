import { useMemo, useState } from "react";
import { api, fmtTime, type ShopSummary } from "./shopApi";
import { taskStatusLabel, toTaskDueAt } from "./taskState";
import { Badge, Card, errMsg, Notice, useAsync } from "./ui";

type Goto = (tab: string) => void;
type AgentRow = { id: number; name: string; skill_name: string; enabled: boolean };
type TaskRow = {
  id: number;
  title: string;
  detail: string;
  status: string;
  due_at: string | null;
  assignee_agent_id: number | null;
};
type ApprovalRow = { id: number; title: string; status: string };

export function CommandPage({ shop, role, goto }: { shop: ShopSummary; role?: string; goto: Goto }) {
  const agents = useAsync(() => api<{ agents: AgentRow[] }>(`/shops/${shop.id}/agents`), [shop.id]);
  const tasks = useAsync(() => api<{ tasks: TaskRow[] }>(`/shops/${shop.id}/tasks`), [shop.id]);
  const approvals = useAsync(
    () => (role === "staff" ? Promise.resolve(null) : api<{ approvals: ApprovalRow[] }>(`/shops/${shop.id}/approvals`)),
    [shop.id, role],
  );
  const [mission, setMission] = useState("");
  const [due, setDue] = useState("");
  const [picked, setPicked] = useState<number[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);

  const enabled = (agents.data?.agents ?? []).filter((agent) => agent.enabled);
  const teamTasks = useMemo(
    () => (tasks.data?.tasks ?? []).filter((task) => task.assignee_agent_id),
    [tasks.data],
  );
  const pending = (approvals.data?.approvals ?? []).filter((row) => row.status === "pending");

  const assign = async () => {
    setError(null);
    setNote(null);
    const title = mission.trim().slice(0, 80);
    try {
      for (const agentId of picked) {
        await api(`/shops/${shop.id}/tasks`, {
          method: "POST",
          json: {
            title: title || "Nhiệm vụ đội ngũ",
            detail: mission.trim(),
            assignee_agent_id: agentId,
            due_at: toTaskDueAt(due),
          },
        });
      }
      setNote(`Đã giao nhiệm vụ cho ${picked.length} agent. Mỗi agent chạy kỹ năng đang gắn với agent đó.`);
      setPicked([]);
      setMission("");
      setDue("");
      tasks.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const run = async (taskId: number) => {
    setError(null);
    setNote(null);
    try {
      await api(`/shops/${shop.id}/tasks/${taskId}/run-agent`, { method: "POST" });
      setNote("Agent đã chạy kỹ năng. Kết quả nằm trong mô tả việc và nhật ký.");
      tasks.reload();
    } catch (e) {
      setError(errMsg(e));
    }
  };

  return (
    <div className="shop-stack">
      <Card title="Giao nhiệm vụ cho đội ngũ">
        <p className="shop-muted">Chủ shop chọn agent và giao cùng một nhiệm vụ. Mỗi agent chạy đúng kỹ năng đang gắn. Nana không tự tách một yêu cầu thành nhiều bước và không có supervisor riêng.</p>
        {error && <Notice kind="error">{error}</Notice>}
        {note && <Notice kind="ok">{note}</Notice>}
        {role === "staff" ? (
          <p className="shop-muted">Nhân viên theo dõi việc đã giao và chạy agent. Tạo việc mới do chủ shop hoặc quản lý.</p>
        ) : (
          <>
            <textarea aria-label="Nhiệm vụ đội ngũ" rows={3} value={mission} onChange={(e) => setMission(e.target.value)} placeholder="Việc cần đội ngũ làm" />
            <div className="shop-form-row">
              <input aria-label="Hạn nhiệm vụ" type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
            </div>
            <div className="shop-agent-grid">
              {enabled.map((agent) => (
                <label key={agent.id} className={`shop-agent-card ${picked.includes(agent.id) ? "shop-agent-card-on" : ""}`}>
                  <strong>{agent.name}</strong>
                  <span className="shop-muted">{agent.skill_name}</span>
                  <input
                    type="checkbox"
                    checked={picked.includes(agent.id)}
                    onChange={() => setPicked((current) => current.includes(agent.id) ? current.filter((id) => id !== agent.id) : [...current, agent.id])}
                  />
                </label>
              ))}
            </div>
            {enabled.length === 0 && <p className="shop-muted">Chưa có agent shop tạo đang bật. Tạo agent trước khi giao nhiệm vụ đội ngũ.</p>}
            <button type="button" className="btn btn-primary" disabled={!mission.trim() || picked.length === 0} onClick={assign}>Giao cho đội ngũ</button>
          </>
        )}
      </Card>

      <Card title="Việc đội ngũ đang theo dõi" actions={<button type="button" className="btn btn-secondary" onClick={() => goto("tasks")}>Công việc</button>}>
        {teamTasks.length === 0 && <p className="shop-muted">Chưa có việc giao cho agent.</p>}
        <ul className="shop-list">
          {teamTasks.map((task) => {
            const agent = agents.data?.agents.find((row) => row.id === task.assignee_agent_id);
            return (
              <li key={task.id}>
                <span>
                  <strong>{task.title}</strong>
                  <div className="shop-muted">{agent?.name || "Agent"}{task.due_at ? ` · ${fmtTime(task.due_at)}` : ""}</div>
                  {task.detail && <div className="shop-muted">{task.detail}</div>}
                </span>
                <span className="shop-post-actions">
                  <Badge tone={task.status === "done" ? "ok" : "warn"}>{taskStatusLabel(task.status, task.due_at)}</Badge>
                  {task.status !== "done" && task.assignee_agent_id ? (
                    <button type="button" className="btn btn-secondary" onClick={() => run(task.id)}>Chạy agent</button>
                  ) : null}
                </span>
              </li>
            );
          })}
        </ul>
      </Card>

      <Card title="Chờ người duyệt" actions={role !== "staff" ? <button type="button" className="btn btn-secondary" onClick={() => goto("approvals")}>Mở duyệt</button> : undefined}>
        {role === "staff" && <p className="shop-muted">Nhân viên không duyệt bài.</p>}
        {role !== "staff" && pending.length === 0 && <p className="shop-muted">Không có bài chờ duyệt. Hành động đăng bài vẫn đi qua hàng chờ duyệt hiện có.</p>}
        <ul className="shop-list">
          {pending.map((row) => (
            <li key={row.id}>
              <button type="button" className="shop-link" onClick={() => goto("approvals")}>{row.title}</button>
              <Badge tone="warn">Chờ duyệt</Badge>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}

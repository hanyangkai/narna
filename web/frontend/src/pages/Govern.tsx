import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import {
  createMemberInvite,
  decideApproval,
  deleteAgentSkill,
  duplicateAgent,
  evaluatePolicy,
  fetchAgentControl,
  fetchAudit,
  applyRetention,
  backupWorkspace,
  fetchCosts,
  fetchEvaluations,
  fetchMembers,
  joinOrganization,
  listAgentSkills,
  listApprovals,
  listDecisionTraces,
  modifyApproval,
  updateAgentControl,
  updateMemberRole,
  applyEvaluations,
  deleteWorkspaceData,
  exportWorkspaceData,
  saveModelPolicy,
  fetchActionPolicy,
  fetchSecurity,
  saveActionPolicy,
  type DecisionTraceSummary,
} from "../api";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

export default function Govern() {
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [traces, setTraces] = useState<DecisionTraceSummary[]>([]);
  const [permission, setPermission] = useState("memory.read");
  const [decision, setDecision] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [approvals, setApprovals] = useState<Array<{ approvalId: string; tool: string; reason?: string; level?: number; adqa?: { dqs?: number }; intendedOutcome?: string; riskLevel?: string; expectedImpact?: string; reversibility?: string; requestingAgent?: string; evidence?: string[] }>>([]);
  const [control, setControl] = useState<Array<{ skillId: string; name: string; paused?: boolean; disabled?: boolean; assignedTasks?: number; completedTasks?: number; failedTasks?: number; successRate?: number | null; promptTokens?: number; estimatedUsd?: number; currentExecution?: string | null }>>([]);
  const [approvalFrom, setApprovalFrom] = useState("3");
  const [policyProviders, setPolicyProviders] = useState("");
  const [evaluation, setEvaluation] = useState<{ count: number; averageDqs: number | null; taskCompletionRate?: number | null; humanInterventionRate?: number | null; costPerTask?: number | null; averageLatencyMs?: number | null; userFeedback?: { rated?: number }; verifiedOutcomes?: number } | null>(null);
  const [securityNote, setSecurityNote] = useState("");
  const [autonomyTool, setAutonomyTool] = useState("http_request");
  const [autonomyBudget, setAutonomyBudget] = useState("1");
  const [audit, setAudit] = useState<{ ok: boolean; count: number; events: Array<{ eventId: string; kind: string }> } | null>(null);
  const [members, setMembers] = useState<Array<{ principal: string; name: string; role: string }>>([]);
  const [inviteRole, setInviteRole] = useState("member");
  const [inviteToken, setInviteToken] = useState("");
  const [joinToken, setJoinToken] = useState("");
  const [costs, setCosts] = useState<{ count: number; estimatedUsd: number; actualAvailable: boolean } | null>(null);
  const [opsNote, setOpsNote] = useState<string | null>(null);
  const [retentionDays, setRetentionDays] = useState("30");

  const reload = () => {
    const key = apiKey();
    Promise.all([
      listAgentSkills(key),
      listDecisionTraces(key),
      listApprovals(key),
      fetchAgentControl(key),
      fetchEvaluations(key),
      fetchAudit(key),
      fetchMembers(key),
      fetchCosts(key),
      fetchActionPolicy(key),
      fetchSecurity(key),
    ])
      .then(([nextSkills, nextTraces, nextApprovals, nextControl, nextEval, nextAudit, nextMembers, nextCosts, nextPolicy, nextSecurity]) => {
        setSecurityNote(nextSecurity.encryptionNote);
        setApprovalFrom(String(nextPolicy.requireApprovalFrom ?? 3));
        setSkills(nextSkills);
        setTraces(nextTraces);
        setApprovals(nextApprovals);
        setControl(nextControl.agents || []);
        setEvaluation(nextEval);
        setAudit({ ok: nextAudit.verify.ok, count: nextAudit.verify.count, events: nextAudit.events });
        setMembers(nextMembers.members || []);
        setCosts(nextCosts);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    reload();
  }, []);

  const remove = async (skillId: string, name: string) => {
    if (!window.confirm(`Xóa agent “${name}”?`)) return;
    try {
      await deleteAgentSkill(skillId, apiKey());
      setSkills((prev) => prev.filter((skill) => skill.skillId !== skillId));
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const check = async () => {
    try {
      const result = await evaluatePolicy(permission, apiKey());
      setDecision(`${result.decision || "unknown"}${result.reasons?.length ? ` · ${result.reasons.join("; ")}` : ""}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className="workspace-page">
      <ExperienceNav />
      <header className="workspace-head">
        <p className="pill-label">Doanh nghiệp</p>
        <h1>Governance, phân quyền và quản trị agent</h1>
        <p>Xem agent đang có, kiểm tra quyền, và mở các bảng quyết định đã có sẵn.</p>
      </header>
      {error && <p className="error">{error}</p>}

      <section className="workspace-section">
        <h2>Quản trị agent</h2>
        {skills.length === 0 ? (
          <p className="muted">Chưa có agent nào được lưu.</p>
        ) : (
          <ul className="workspace-list">
            {skills.map((skill) => (
              <li key={skill.skillId}>
                <span>{skill.name}</span>
                <button type="button" className="btn btn-secondary" onClick={() => void remove(skill.skillId, skill.name)}>
                  Xóa
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="workspace-section">
        <h2>Hộp duyệt</h2>
        {approvals.length === 0 ? (
          <p className="muted">Không có việc đang chờ duyệt.</p>
        ) : (
          <ul className="workspace-list">
            {approvals.map((approval) => (
              <li key={approval.approvalId}>
                <strong>{approval.tool}</strong>
                <span>{approval.reason}</span>
                <span>Mức {approval.level ?? "—"} · ADQA {approval.adqa?.dqs ?? "—"} · {approval.riskLevel || ((approval.level ?? 0) >= 4 ? "rủi ro cao" : "rủi ro vừa")}</span>
                {approval.intendedOutcome && <span>Kết quả dự kiến: {approval.intendedOutcome}</span>}
                {approval.requestingAgent && <span>Agent yêu cầu: {approval.requestingAgent}</span>}
                {approval.expectedImpact && <span>Tác động: {approval.expectedImpact}</span>}
                {approval.reversibility && <span>Hoàn tác: {approval.reversibility}</span>}
                {!!approval.evidence?.length && <span>Bằng chứng: {approval.evidence.join(", ")}</span>}
                <button type="button" className="btn btn-secondary" onClick={() => void decideApproval(approval.approvalId, "approve", apiKey()).then(reload)}>
                  Duyệt
                </button>
                <button type="button" className="btn btn-secondary" onClick={() => void decideApproval(approval.approvalId, "deny", apiKey()).then(reload)}>
                  Từ chối
                </button>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    const next = window.prompt("Sửa lý do duyệt", approval.reason || "");
                    if (!next) return;
                    void modifyApproval(approval.approvalId, next, apiKey()).then(reload);
                  }}
                >
                  Sửa
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="workspace-section">
        <h2>Điều khiển agent</h2>
        <ul className="workspace-list">
          {control.map((agent) => (
            <li key={agent.skillId}>
              <span>
                {agent.name}{agent.disabled ? " · đã tắt" : agent.paused ? " · tạm dừng" : ""}
                {` · việc ${agent.assignedTasks ?? 0} · xong ${agent.completedTasks ?? 0} · lỗi ${agent.failedTasks ?? 0}`}
                {` · token ${agent.promptTokens ?? 0} · ước tính $${agent.estimatedUsd ?? 0}`}
                {agent.successRate != null ? ` · thành công ${Math.round(agent.successRate * 100)}%` : ""}
                {agent.currentExecution ? ` · đang chạy ${agent.currentExecution}` : ""}
              </span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => void updateAgentControl(agent.skillId, { paused: !agent.paused }, apiKey()).then(reload)}
              >
                {agent.paused ? "Chạy lại" : "Tạm dừng"}
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => void updateAgentControl(agent.skillId, { disabled: !agent.disabled }, apiKey()).then(reload)}
              >
                {agent.disabled ? "Bật lại" : "Tắt agent"}
              </button>
              <button type="button" className="btn btn-secondary" onClick={() => void duplicateAgent(agent.skillId, apiKey()).then(reload)}>
                Nhân bản
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2>Đánh giá</h2>
        <p>
          {evaluation
            ? `${evaluation.count} quyết định · DQS trung bình ${evaluation.averageDqs ?? "—"} · hoàn thành việc ${evaluation.taskCompletionRate ?? "—"} · can thiệp ${evaluation.humanInterventionRate ?? "—"} · chi phí mỗi việc ${evaluation.costPerTask ?? "—"} · độ trễ ${evaluation.averageLatencyMs ?? "—"} ms · phản hồi ${evaluation.userFeedback?.rated ?? 0} · kết quả đã xác minh ${evaluation.verifiedOutcomes ?? 0}`
            : "Chưa có số liệu đánh giá."}
        </p>
      </section>

      <section className="workspace-section">
        <h2>Nhật ký chống sửa</h2>
        <p>{audit ? `${audit.ok ? "Chuỗi hash hợp lệ" : "Chuỗi hash lỗi"} · ${audit.count} sự kiện` : "Chưa tải nhật ký."}</p>
        <ul className="workspace-list">
          {(audit?.events || []).slice(-8).map((event) => (
            <li key={event.eventId}>{event.kind}</li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2>Thành viên và vai trò</h2>
        <ul className="workspace-list">
          {members.map((member) => (
            <li key={member.principal}>
              <span>{member.name} · {member.role}</span>
              <select
                value={member.role}
                aria-label={`Vai trò ${member.name}`}
                onChange={(e) => void updateMemberRole(member.principal, e.target.value, apiKey()).then(reload)}
              >
                <option value="owner">owner</option>
                <option value="admin">admin</option>
                <option value="member">member</option>
                <option value="viewer">viewer</option>
              </select>
            </li>
          ))}
        </ul>
        <div className="workspace-form">
          <select value={inviteRole} onChange={(e) => setInviteRole(e.target.value)} aria-label="Vai trò lời mời">
            <option value="admin">admin</option>
            <option value="member">member</option>
            <option value="viewer">viewer</option>
          </select>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void createMemberInvite(inviteRole, apiKey())
                .then((invite) => setInviteToken(invite.token))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tạo lời mời
          </button>
        </div>
        {inviteToken && <p>Mã mời: <code>{inviteToken}</code></p>}
        <div className="workspace-form">
          <input value={joinToken} onChange={(e) => setJoinToken(e.target.value)} placeholder="Mã mời" aria-label="Mã mời" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void joinOrganization(joinToken, apiKey())
                .then(() => {
                  setJoinToken("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tham gia
          </button>
        </div>
      </section>

      <section className="workspace-section">
        <h2>Chi phí</h2>
        <p>
          {costs
            ? `${costs.count} lượt · ước tính $${costs.estimatedUsd}${costs.actualAvailable ? "" : " · chi phí thực tế chưa có từ nhà cung cấp"}`
            : "Chưa có sổ chi phí."}
        </p>
      </section>

      <section className="workspace-section">
        <h2>Phân quyền</h2>
        <div className="workspace-form">
          <input
            value={permission}
            onChange={(e) => setPermission(e.target.value)}
            aria-label="Quyền cần kiểm tra"
          />
          <button type="button" className="btn btn-primary" onClick={() => void check()}>
            Kiểm tra quyền
          </button>
        </div>
        {decision && <p>Kết quả: {decision}</p>}
        <div className="workspace-form">
          <input value={approvalFrom} onChange={(e) => setApprovalFrom(e.target.value)} aria-label="Mức cần duyệt" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void saveActionPolicy(Number(approvalFrom) || 3, apiKey())
                .then(() => setOpsNote("Đã lưu mức hành động cần duyệt."))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu mức duyệt
          </button>
        </div>
        <div className="workspace-form">
          <input value={autonomyTool} onChange={(e) => setAutonomyTool(e.target.value)} aria-label="Công cụ tự chủ" />
          <input value={autonomyBudget} onChange={(e) => setAutonomyBudget(e.target.value)} aria-label="Ngân sách tự chủ" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void saveActionPolicy(Number(approvalFrom) || 3, apiKey(), {
                enabled: true,
                allowedTools: autonomyTool.split(",").map((item) => item.trim()).filter(Boolean),
                budgetUsd: Number(autonomyBudget) || 0,
                maxLevel: 3,
                dataSensitivityMax: "internal",
              })
                .then(() => setOpsNote("Đã lưu tự chủ có giới hạn."))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu tự chủ giới hạn
          </button>
        </div>
        <p>{securityNote || "Chưa tải trạng thái mã hóa."}</p>
      </section>

      <section className="workspace-section" id="activity">
        <h2>Sao lưu và hạn lưu</h2>
        <div className="workspace-form">
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void backupWorkspace(apiKey())
                .then((result) => setOpsNote(`Đã sao lưu ${result.file}`))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Sao lưu
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void exportWorkspaceData(apiKey())
                .then((blob) => {
                  const url = URL.createObjectURL(blob);
                  const link = document.createElement("a");
                  link.href = url;
                  link.download = "narna-workspace.zip";
                  link.click();
                  URL.revokeObjectURL(url);
                  setOpsNote("Đã xuất dữ liệu không gian. Token OAuth không nằm trong tệp.");
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Xuất dữ liệu
          </button>
          <input value={retentionDays} onChange={(e) => setRetentionDays(e.target.value)} aria-label="Số ngày lưu" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void applyRetention(Number(retentionDays) || 30, apiKey())
                .then((result) => setOpsNote(`Đã áp dụng hạn ${result.retention.days} ngày, xóa ${result.retention.removed} tệp.`))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Áp dụng hạn lưu
          </button>
        </div>
        {opsNote && <p className="muted">{opsNote}</p>}
        <div className="workspace-form">
          <input value={policyProviders} onChange={(e) => setPolicyProviders(e.target.value)} placeholder="Nhà cung cấp được phép" aria-label="Nhà cung cấp được phép" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void saveModelPolicy(
                { defaultMode: "cheap", allowedProviders: policyProviders.split(",").map((item) => item.trim()).filter(Boolean) },
                apiKey()
              )
                .then(() => setOpsNote("Đã lưu chính sách model."))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu chính sách model
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void applyEvaluations(apiKey())
                .then((result) => setOpsNote(result.note))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Ghi chú cải thiện agent
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              if (!window.confirm("Xóa hội thoại, tài liệu, artifact và bộ nhớ của không gian này?")) return;
              void deleteWorkspaceData(apiKey())
                .then((result) => setOpsNote(`Đã xóa ${result.removedFiles} tệp. Nhật ký và thành viên được giữ.`))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Xóa dữ liệu không gian
          </button>
        </div>
      </section>

      <section className="workspace-section">
        <h2>Governance</h2>
        <ul className="workspace-list">
          <li>
            <Link to="/console/decision">Decision console</Link>
          </li>
          <li>
            <Link to="/console/guardian">Guardian console</Link>
          </li>
          <li>
            <Link to="/console">Runs và sessions</Link>
          </li>
        </ul>
        <h3>Quyết định gần đây</h3>
        {traces.length === 0 ? (
          <p className="muted">Chưa có quyết định nào được ghi.</p>
        ) : (
          <ul className="workspace-list">
            {traces.map((trace) => (
              <li key={trace.traceId}>
                {trace.goal || trace.traceId} · DQS {trace.dqs ?? "—"}
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

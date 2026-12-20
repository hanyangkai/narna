import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import {
  deleteAgentSkill,
  evaluatePolicy,
  listAgentSkills,
  listDecisionTraces,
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

  useEffect(() => {
    const key = apiKey();
    Promise.all([listAgentSkills(key), listDecisionTraces(key)])
      .then(([nextSkills, nextTraces]) => {
        setSkills(nextSkills);
        setTraces(nextTraces);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  const remove = async (skillId: string, name: string) => {
    if (!window.confirm(`Xóa agent “${name}”?`)) return;
    try {
      await deleteAgentSkill(skillId, apiKey());
      setSkills((prev) => prev.filter((skill) => skill.skillId !== skillId));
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

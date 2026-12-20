import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import {
  createAgentProject,
  installAgentTemplate,
  listAgentProjects,
  listAgentSkills,
  listAgentTemplates,
  listDecisionTraces,
  updateAgentProject,
  type AgentProject,
  type AgentTemplate,
  type DecisionTraceSummary,
} from "../api";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

export default function Work() {
  const navigate = useNavigate();
  const [templates, setTemplates] = useState<AgentTemplate[]>([]);
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [projects, setProjects] = useState<AgentProject[]>([]);
  const [traces, setTraces] = useState<DecisionTraceSummary[]>([]);
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [error, setError] = useState<string | null>(null);

  const reload = () => {
    const key = apiKey();
    Promise.all([
      listAgentTemplates(),
      listAgentSkills(key),
      listAgentProjects(key),
      listDecisionTraces(key),
    ])
      .then(([nextTemplates, nextSkills, nextProjects, nextTraces]) => {
        setTemplates(nextTemplates);
        setSkills(nextSkills);
        setProjects(nextProjects);
        setTraces(nextTraces);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    reload();
  }, []);

  const addMember = async (template: AgentTemplate) => {
    try {
      await installAgentTemplate(template.templateId, apiKey());
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const addProject = async () => {
    try {
      await createAgentProject({ name, goal }, apiKey());
      setName("");
      setGoal("");
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const assign = (project: AgentProject) => {
    sessionStorage.setItem(
      "narna_assign_draft",
      project.goal || `Làm việc cho dự án ${project.name}`
    );
    void updateAgentProject(project.projectId, { status: "active" }, apiKey()).catch(() => undefined);
    navigate("/ask");
  };

  return (
    <div className="workspace-page">
      <ExperienceNav />
      <header className="workspace-head">
        <p className="pill-label">Kinh doanh</p>
        <h1>Đội ngũ AI, dự án và báo cáo</h1>
        <p>Thêm người trong đội, tạo dự án, rồi giao việc. Báo cáo lấy từ các quyết định đã chạy.</p>
      </header>
      {error && <p className="error">{error}</p>}

      <section className="workspace-section">
        <h2>Đội ngũ AI</h2>
        {skills.length === 0 ? (
          <p className="muted">Chưa có ai trong đội. Chọn một vai trò để thêm.</p>
        ) : (
          <ul className="workspace-list">
            {skills.map((skill) => (
              <li key={skill.skillId}>{skill.name}</li>
            ))}
          </ul>
        )}
        <div className="ask-templates">
          {templates.map((template) => (
            <button
              key={template.templateId}
              type="button"
              className="ask-template"
              onClick={() => void addMember(template)}
            >
              <strong>{template.name}</strong>
              <span>{template.summary}</span>
            </button>
          ))}
        </div>
      </section>

      <section className="workspace-section">
        <h2>Dự án</h2>
        <div className="workspace-form">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên dự án" aria-label="Tên dự án" />
          <input value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="Kết quả cần đạt" aria-label="Kết quả cần đạt" />
          <button type="button" className="btn btn-primary" onClick={() => void addProject()}>
            Tạo dự án
          </button>
        </div>
        {projects.length === 0 ? (
          <p className="muted">Chưa có dự án.</p>
        ) : (
          <ul className="workspace-list">
            {projects.map((project) => (
              <li key={project.projectId}>
                <strong>{project.name}</strong>
                <span>{project.goal || "Chưa có mục tiêu"} · {project.status}</span>
                <button type="button" className="btn btn-secondary" onClick={() => assign(project)}>
                  Giao việc
                </button>
                {project.status !== "done" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      void updateAgentProject(project.projectId, { status: "done" }, apiKey())
                        .then(reload)
                        .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                    }}
                  >
                    Xong
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="workspace-section">
        <h2>Báo cáo</h2>
        {traces.length === 0 ? (
          <p className="muted">Chưa có báo cáo. Giao một việc để NARNA ghi lại quyết định.</p>
        ) : (
          <ul className="workspace-list">
            {traces.map((trace) => (
              <li key={trace.traceId}>
                <strong>{trace.goal || trace.traceId}</strong>
                <span>
                  DQS {trace.dqs ?? "—"}
                </span>
              </li>
            ))}
          </ul>
        )}
        <p>
          <Link to="/ask">Quay lại ô giao việc</Link>
        </p>
      </section>
    </div>
  );
}

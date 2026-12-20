import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import {
  createAgentProject,
  attachAgentTask,
  commentAgentTask,
  createAgentTask,
  createGoal,
  saveCommandLayout,
  createDepartment,
  fetchCommandCenter,
  ingestKnowledgeDoc,
  ingestKnowledgeUrl,
  installAgentTemplate,
  listScopedMemory,
  runWorkforce,
  fetchWorkforce,
  cancelWorkforce,
  ingestConversation,
  saveScopedMemory,
  uploadKnowledgeFile,
  listAgentProjects,
  listAgentSkills,
  listAgentTasks,
  listAgentTemplates,
  listDecisionTraces,
  listDepartments,
  listKnowledgeDocs,
  fetchPins,
  savePins,
  updateAgentProject,
  updateAgentTask,
  fetchOrganization,
  saveOrganization,
  createTaskReport,
  type AgentProject,
  type AgentTask,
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
  const [tasks, setTasks] = useState<AgentTask[]>([]);
  const [taskTitle, setTaskTitle] = useState("");
  const [taskAssignee, setTaskAssignee] = useState("");
  const [taskPriority, setTaskPriority] = useState("normal");
  const [taskDue, setTaskDue] = useState("");
  const [commentDraft, setCommentDraft] = useState<Record<string, string>>({});
  const [docQuery, setDocQuery] = useState("");
  const [docUrl, setDocUrl] = useState("");
  const [memoryText, setMemoryText] = useState("");
  const [memoryCategory, setMemoryCategory] = useState("organization");
  const [memories, setMemories] = useState<Array<{ memoryId: string; category: string; text: string }>>([]);
  const [departments, setDepartments] = useState<Array<{ departmentId: string; name: string }>>([]);
  const [departmentName, setDepartmentName] = useState("");
  const [docs, setDocs] = useState<Array<{ docId: string; title: string; embeddingMode?: string }>>([]);
  const [embeddingNote, setEmbeddingNote] = useState("");
  const [docTitle, setDocTitle] = useState("");
  const [docText, setDocText] = useState("");
  const [docVisibility, setDocVisibility] = useState("tenant");
  const [docDepartment, setDocDepartment] = useState("");
  const [objective, setObjective] = useState("");
  const [command, setCommand] = useState<{
    openTasks: Array<{ taskId: string; title: string; status?: string }>;
    alerts: Array<{ text: string }>;
    layout?: { widgets?: string[] };
    goals?: Array<{ goalId: string; title: string; kpi?: string }>;
    notifications?: Array<{ notificationId: string; text: string }>;
    insights?: Array<{ text: string }>;
    upcomingDeadlines?: Array<{ taskId: string; title: string; dueAt?: string }>;
    overdueTasks?: Array<{ taskId: string; title: string; dueAt?: string }>;
  } | null>(null);
  const [workforceNote, setWorkforceNote] = useState<string | null>(null);
  const [workforceRunId, setWorkforceRunId] = useState<string | null>(null);
  const [goalTitle, setGoalTitle] = useState("");
  const [goalKpi, setGoalKpi] = useState("");
  const [dependsOn, setDependsOn] = useState("");
  const [attachDoc, setAttachDoc] = useState<Record<string, string>>({});
  const [orgName, setOrgName] = useState("");
  const [orgIndustry, setOrgIndustry] = useState("");
  const [orgAbout, setOrgAbout] = useState("");
  const [orgTimezone, setOrgTimezone] = useState("UTC");
  const [orgBudget, setOrgBudget] = useState("");
  const [reportNote, setReportNote] = useState<string | null>(null);
  const [pinnedProjects, setPinnedProjects] = useState<string[]>([]);

  const reload = () => {
    const key = apiKey();
    Promise.all([
      listAgentTemplates(),
      listAgentSkills(key),
      listAgentProjects(key),
      listDecisionTraces(key),
      listAgentTasks(key),
      listDepartments(key),
      listKnowledgeDocs(key, docQuery || undefined),
      fetchCommandCenter(key),
      listScopedMemory(key),
      fetchOrganization(key),
      fetchPins(key),
    ])
      .then(([nextTemplates, nextSkills, nextProjects, nextTraces, nextTasks, nextDepartments, nextDocs, nextCommand, nextMemories, nextOrg, nextPins]) => {
        setPinnedProjects(nextPins.projects || []);
        setOrgName(nextOrg.name || "");
        setOrgIndustry(nextOrg.industry || "");
        setOrgAbout(nextOrg.about || "");
        setOrgTimezone(nextOrg.timezone || "UTC");
        setOrgBudget(nextOrg.budgetUsd == null ? "" : String(nextOrg.budgetUsd));
        setTemplates(nextTemplates);
        setSkills(nextSkills);
        setProjects(nextProjects);
        setTraces(nextTraces);
        setTasks(nextTasks);
        setDepartments(nextDepartments);
        setDocs(nextDocs);
        const mode = nextDocs.find((doc) => doc.embeddingMode)?.embeddingMode;
        setEmbeddingNote(
          docQuery
            ? mode === "provider"
              ? "Tìm bằng embedding của nhà cung cấp đã cấu hình."
              : "Tìm bằng vector cục bộ. Embedding nhà cung cấp chỉ chạy khi có khóa hoặc địa chỉ embedding."
            : ""
        );
        setCommand(nextCommand);
        setMemories(nextMemories);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    reload();
  }, [docQuery]);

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
      {workforceNote && <p className="muted">{workforceNote}</p>}

      <section className="workspace-section" id="organization">
        <h2>Hồ sơ tổ chức</h2>
        <div className="workspace-form workspace-form-stack">
          <input value={orgName} onChange={(e) => setOrgName(e.target.value)} placeholder="Tên tổ chức" aria-label="Tên tổ chức" />
          <input value={orgIndustry} onChange={(e) => setOrgIndustry(e.target.value)} placeholder="Ngành" aria-label="Ngành" />
          <input value={orgAbout} onChange={(e) => setOrgAbout(e.target.value)} placeholder="Mô tả ngắn" aria-label="Mô tả tổ chức" />
          <input value={orgTimezone} onChange={(e) => setOrgTimezone(e.target.value)} placeholder="Múi giờ, ví dụ Asia/Saigon" aria-label="Múi giờ" />
          <input value={orgBudget} onChange={(e) => setOrgBudget(e.target.value)} placeholder="Ngưỡng chi phí USD" aria-label="Ngưỡng chi phí" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void saveOrganization(
                {
                  name: orgName,
                  industry: orgIndustry,
                  about: orgAbout,
                  timezone: orgTimezone,
                  budgetUsd: orgBudget.trim() ? Number(orgBudget) : null,
                },
                apiKey()
              )
                .then(reload)
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu hồ sơ
          </button>
        </div>
      </section>

      <section className="workspace-section" id="command">
        <h2>Trung tâm điều hành</h2>
        <div className="workspace-form">
          {["alerts", "tasks", "approvals", "goals", "notifications"].map((widget) => (
            <label key={widget}>
              <input
                type="checkbox"
                checked={(command?.layout?.widgets || ["alerts", "tasks", "approvals", "goals", "notifications"]).includes(widget)}
                onChange={(e) => {
                  const current = command?.layout?.widgets || ["alerts", "tasks", "approvals", "goals", "notifications"];
                  const next = e.target.checked ? [...current, widget] : current.filter((item) => item !== widget);
                  void saveCommandLayout(next.length ? next : ["alerts"], apiKey()).then(reload);
                }}
              />
              {widget}
            </label>
          ))}
        </div>
        {(command?.goals || []).map((goal) => (
          <p key={goal.goalId}>{goal.title}{goal.kpi ? ` · ${goal.kpi}` : ""}</p>
        ))}
        {(command?.notifications || []).slice(0, 5).map((note) => (
          <p key={note.notificationId}>{note.text}</p>
        ))}
        {(command?.insights || []).map((insight) => (
          <p key={insight.text}>{insight.text}</p>
        ))}
        {(command?.openTasks || []).length > 0 && (
          <ul className="workspace-list" aria-label="Việc đang mở">
            {(command?.openTasks || []).map((task) => (
              <li key={task.taskId}>{task.title}{task.status ? ` · ${task.status}` : ""}</li>
            ))}
          </ul>
        )}
        {(command?.overdueTasks || []).map((task) => (
          <p key={`overdue-${task.taskId}`}>Quá hạn: {task.title}{task.dueAt ? ` · ${task.dueAt}` : ""}</p>
        ))}
        {(command?.upcomingDeadlines || []).map((task) => (
          <p key={`upcoming-${task.taskId}`}>Sắp đến hạn: {task.title}{task.dueAt ? ` · ${task.dueAt}` : ""}</p>
        ))}
        <div className="workspace-form">
          <input value={goalTitle} onChange={(e) => setGoalTitle(e.target.value)} placeholder="Mục tiêu" aria-label="Mục tiêu" />
          <input value={goalKpi} onChange={(e) => setGoalKpi(e.target.value)} placeholder="KPI" aria-label="KPI" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void createGoal({ title: goalTitle, kpi: goalKpi }, apiKey())
                .then(() => {
                  setGoalTitle("");
                  setGoalKpi("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu mục tiêu
          </button>
        </div>
        {(command?.alerts || []).length === 0 ? (
          <p className="muted">Không có cảnh báo từ việc, duyệt, hoặc workflow đang lưu.</p>
        ) : (
          <ul className="workspace-list">
            {(command?.alerts || []).map((alert) => (
              <li key={alert.text}>{alert.text}</li>
            ))}
          </ul>
        )}
        <div className="workspace-form workspace-form-stack">
          <input
            value={objective}
            onChange={(e) => setObjective(e.target.value)}
            placeholder="Ví dụ: lập chiến lược vào thị trường"
            aria-label="Mục tiêu cho đội ngũ"
          />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void runWorkforce(objective, apiKey())
                .then(async (run) => {
                  setWorkforceRunId(run.runId);
                  setWorkforceNote(`Đội ngũ: ${run.status}`);
                  setObjective("");
                  for (let attempt = 0; attempt < 80; attempt += 1) {
                    const current = await fetchWorkforce(run.runId, apiKey());
                    const last = (current.progress || []).slice(-1)[0]?.text;
                    setWorkforceNote(`Đội ngũ: ${current.status}${last ? ` · ${last}` : ""}`);
                    if (["done", "error", "cancelled"].includes(current.status)) {
                      reload();
                      return;
                    }
                    await new Promise((resolve) => setTimeout(resolve, 500));
                  }
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Giao cho đội ngũ
          </button>
          {workforceRunId && (
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                void cancelWorkforce(workforceRunId, apiKey())
                  .then(() => setWorkforceNote("Đã yêu cầu dừng đội ngũ."))
                  .catch((e) => setError(e instanceof Error ? e.message : String(e)));
              }}
            >
              Dừng đội ngũ
            </button>
          )}
        </div>
      </section>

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

      <section className="workspace-section" id="projects">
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
                <strong>{project.name}{pinnedProjects.includes(project.projectId) ? " · đã ghim" : ""}</strong>
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    const next = pinnedProjects.includes(project.projectId)
                      ? pinnedProjects.filter((id) => id !== project.projectId)
                      : [...pinnedProjects, project.projectId];
                    void savePins({ projects: next }, apiKey()).then((pins) => setPinnedProjects(pins.projects));
                  }}
                >
                  {pinnedProjects.includes(project.projectId) ? "Bỏ ghim" : "Ghim"}
                </button>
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

      <section className="workspace-section" id="tasks">
        <h2>Việc</h2>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => {
            void createTaskReport(apiKey())
              .then((result) => setReportNote(`Đã lưu ${result.artifact.title}`))
              .catch((e) => setError(e instanceof Error ? e.message : String(e)));
          }}
        >
          Tạo báo cáo việc
        </button>
        {reportNote && <p className="muted">{reportNote}</p>}
        <div className="workspace-form">
          <input value={taskTitle} onChange={(e) => setTaskTitle(e.target.value)} placeholder="Tên việc" aria-label="Tên việc" />
          <select value={taskPriority} onChange={(e) => setTaskPriority(e.target.value)} aria-label="Mức ưu tiên">
            <option value="low">Thấp</option>
            <option value="normal">Bình thường</option>
            <option value="high">Cao</option>
          </select>
          <input value={taskDue} onChange={(e) => setTaskDue(e.target.value)} placeholder="Hạn, ví dụ 2026-12-31" aria-label="Hạn việc" />
          <input value={dependsOn} onChange={(e) => setDependsOn(e.target.value)} placeholder="Phụ thuộc mã việc" aria-label="Phụ thuộc việc" />
          <select value={taskAssignee} onChange={(e) => setTaskAssignee(e.target.value)} aria-label="Giao cho agent">
            <option value="">Chưa giao agent</option>
            {skills.map((skill) => (
              <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>
            ))}
          </select>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void createAgentTask({ title: taskTitle, priority: taskPriority, dueAt: taskDue || undefined, dependsOn: dependsOn ? [dependsOn] : undefined, assignee: taskAssignee || undefined }, apiKey())
                .then(() => {
                  setTaskTitle("");
                  setDependsOn("");
                  setTaskAssignee("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tạo việc
          </button>
        </div>
        {tasks.length === 0 ? (
          <p className="muted">Chưa có việc. Có thể gõ “tạo việc …” trong ô Giao việc.</p>
        ) : (
          <ul className="workspace-list">
            {tasks.map((task) => (
              <li key={task.taskId}>
                <strong>{task.title}</strong>
                <span>{task.status} · {task.priority || "normal"}{task.assignee ? ` · ${skills.find((skill) => skill.skillId === task.assignee)?.name || task.assignee}` : ""}{task.dueAt ? ` · hạn ${task.dueAt}` : ""}{(task.dependsOn || []).length ? ` · phụ thuộc ${(task.dependsOn || []).join(", ")}` : ""}</span>
                <input
                  value={attachDoc[task.taskId] || ""}
                  onChange={(e) => setAttachDoc((prev) => ({ ...prev, [task.taskId]: e.target.value }))}
                  placeholder="Mã tài liệu"
                  aria-label={`Đính kèm ${task.title}`}
                />
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    void attachAgentTask(task.taskId, attachDoc[task.taskId] || "", apiKey())
                      .then(reload)
                      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                  }}
                >
                  Đính kèm
                </button>
                <input
                  value={commentDraft[task.taskId] || ""}
                  onChange={(e) => setCommentDraft((prev) => ({ ...prev, [task.taskId]: e.target.value }))}
                  placeholder="Ghi chú"
                  aria-label={`Ghi chú ${task.title}`}
                />
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    void commentAgentTask(task.taskId, commentDraft[task.taskId] || "", apiKey())
                      .then(() => {
                        setCommentDraft((prev) => ({ ...prev, [task.taskId]: "" }));
                        reload();
                      })
                      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                  }}
                >
                  Ghi chú
                </button>
                {(task.comments || []).map((comment) => (
                  <span key={`${task.taskId}-${comment.text}`}>{comment.text}</span>
                ))}
                {task.status !== "done" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      void updateAgentTask(task.taskId, { status: "done" }, apiKey())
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
        <h2>Phòng ban</h2>
        <div className="workspace-form">
          <input value={departmentName} onChange={(e) => setDepartmentName(e.target.value)} placeholder="Tên phòng ban" aria-label="Tên phòng ban" />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void createDepartment(departmentName, apiKey())
                .then(() => {
                  setDepartmentName("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tạo phòng ban
          </button>
        </div>
        <ul className="workspace-list">
          {departments.map((department) => (
            <li key={department.departmentId}>{department.name}</li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2 id="knowledge">Tài liệu</h2>
        {embeddingNote && <p className="muted">{embeddingNote}</p>}
        <div className="workspace-form workspace-form-stack">
          <input value={docQuery} onChange={(e) => setDocQuery(e.target.value)} placeholder="Tìm tài liệu" aria-label="Tìm tài liệu" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              const sessionId = localStorage.getItem("narna_ask_session") || "";
              if (!sessionId) {
                setError("Chưa có hội thoại để lưu vào kiến thức.");
                return;
              }
              void ingestConversation(sessionId, apiKey())
                .then(() => reload())
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu hội thoại gần nhất
          </button>
          <input value={docUrl} onChange={(e) => setDocUrl(e.target.value)} placeholder="https://..." aria-label="Địa chỉ tài liệu" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void ingestKnowledgeUrl(docUrl, apiKey())
                .then(() => {
                  setDocUrl("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lấy từ địa chỉ
          </button>
          <input value={docTitle} onChange={(e) => setDocTitle(e.target.value)} placeholder="Tên tài liệu" aria-label="Tên tài liệu" />
          <textarea value={docText} onChange={(e) => setDocText(e.target.value)} placeholder="Nội dung" aria-label="Nội dung tài liệu" rows={4} />
          <select value={docVisibility} onChange={(e) => setDocVisibility(e.target.value)} aria-label="Phạm vi tài liệu">
            <option value="tenant">Cả tổ chức</option>
            <option value="private">Riêng tôi</option>
            <option value="department">Theo phòng ban</option>
          </select>
          {docVisibility === "department" && (
            <select value={docDepartment} onChange={(e) => setDocDepartment(e.target.value)} aria-label="Phòng ban tài liệu">
              <option value="">Chọn phòng ban</option>
              {departments.map((department) => (
                <option key={department.departmentId} value={department.departmentId}>
                  {department.name}
                </option>
              ))}
            </select>
          )}
          <input
            type="file"
            aria-label="Tải tài liệu"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (!file) return;
              const reader = new FileReader();
              reader.onload = () => {
                const result = String(reader.result || "");
                const base64 = result.includes(",") ? result.split(",", 2)[1] : "";
                void uploadKnowledgeFile(
                  {
                    filename: file.name,
                    contentBase64: base64,
                    visibility: docVisibility,
                    departmentId: docDepartment || undefined,
                  },
                  apiKey()
                )
                  .then(reload)
                  .catch((e) => setError(e instanceof Error ? e.message : String(e)));
              };
              reader.readAsDataURL(file);
            }}
          />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void ingestKnowledgeDoc(
                { title: docTitle, text: docText, visibility: docVisibility, departmentId: docDepartment || undefined },
                apiKey()
              )
                .then(() => {
                  setDocTitle("");
                  setDocText("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu tài liệu
          </button>
        </div>
        <ul className="workspace-list">
          {docs.map((doc) => (
            <li key={doc.docId}>{doc.title}</li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2>Trí nhớ</h2>
        <div className="workspace-form workspace-form-stack">
          <select value={memoryCategory} onChange={(e) => setMemoryCategory(e.target.value)} aria-label="Loại trí nhớ">
            <option value="user">Người dùng</option>
            <option value="organization">Tổ chức</option>
            <option value="project">Dự án</option>
            <option value="agent">Agent</option>
            <option value="conversation">Hội thoại</option>
            <option value="decision">Quyết định</option>
            <option value="procedural">Quy trình</option>
          </select>
          <input value={memoryText} onChange={(e) => setMemoryText(e.target.value)} placeholder="Điều cần nhớ" aria-label="Điều cần nhớ" />
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void saveScopedMemory({ category: memoryCategory, text: memoryText, visibility: "tenant" }, apiKey())
                .then(() => {
                  setMemoryText("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu trí nhớ
          </button>
        </div>
        <ul className="workspace-list">
          {memories.map((memory) => (
            <li key={memory.memoryId}>{memory.category} · {memory.text}</li>
          ))}
        </ul>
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

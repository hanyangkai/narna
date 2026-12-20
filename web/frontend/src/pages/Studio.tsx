import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import {
  createAgentJob,
  createBuiltAgent,
  createWorkflow,
  draftAgent,
  draftWorkflow,
  duplicateAgent,
  connectIntegration,
  fetchMarketplace,
  listAgentJobs,
  listAgentSkills,
  fetchArtifact,
  listArtifacts,
  listWorkflows,
  runWorkflow,
  saveArtifact,
  updateWorkflow,
  updateArtifact,
  disconnectIntegration,
  fireWorkflowEvent,
  exportBuiltAgent,
  syncIntegration,
  saveIntegrationSettings,
  createWebhook,
  fetchPins,
  listWebhooks,
  savePins,
  type WorkflowNode,
} from "../api";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function executionLimitsFromDraft(raw: string, fallback: unknown): unknown {
  const text = raw.trim();
  if (!text) return fallback;
  if (/^\d+$/.test(text)) return { maxToolRounds: Number(text) };
  try {
    const parsed = JSON.parse(text) as unknown;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed;
  } catch {
    return { note: text };
  }
  return { note: text };
}

export default function Studio() {
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [jobs, setJobs] = useState<Array<{ jobId: string; prompt: string }>>([]);
  const [name, setName] = useState("");
  const [body, setBody] = useState("");
  const [prompt, setPrompt] = useState("");
  const [schedule, setSchedule] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [workflows, setWorkflows] = useState<Array<{ workflowId: string; name: string; status?: string }>>([]);
  const [workflowName, setWorkflowName] = useState("");
  const [artifacts, setArtifacts] = useState<Array<{ artifactId: string; title: string; kind?: string; sessionId?: string | null; projectId?: string | null }>>([]);
  const [webhooks, setWebhooks] = useState<Array<{ webhookId: string; name: string; event: string; path?: string }>>([]);
  const [hookName, setHookName] = useState("");
  const [hookEvent, setHookEvent] = useState("");
  const [hookSecret, setHookSecret] = useState<string | null>(null);
  const [artifactTitle, setArtifactTitle] = useState("");
  const [artifactText, setArtifactText] = useState("");
  const [connectors, setConnectors] = useState<Array<{ id: string; name: string; ready: boolean; status: string }>>([]);
  const [description, setDescription] = useState("");
  const [draftName, setDraftName] = useState("");
  const [draftInstructions, setDraftInstructions] = useState("");
  const [draftSpec, setDraftSpec] = useState<Record<string, unknown> | null>(null);
  const [draftTools, setDraftTools] = useState("");
  const [draftModel, setDraftModel] = useState("");
  const [draftMetrics, setDraftMetrics] = useState("");
  const [draftObjectives, setDraftObjectives] = useState("");
  const [draftKnowledge, setDraftKnowledge] = useState("");
  const [draftMemory, setDraftMemory] = useState("");
  const [draftScope, setDraftScope] = useState("");
  const [draftLimits, setDraftLimits] = useState("");
  const [draftGovernance, setDraftGovernance] = useState("");
  const [eventName, setEventName] = useState("");
  const [edgeFrom, setEdgeFrom] = useState("");
  const [edgeTo, setEdgeTo] = useState("");
  const [edgeWhen, setEdgeWhen] = useState("always");
  const [edges, setEdges] = useState<Array<{ from: string; to: string; when: string }>>([]);
  const [preview, setPreview] = useState("");
  const [nodeSchedule, setNodeSchedule] = useState("");
  const [nodeTimezone, setNodeTimezone] = useState("Asia/Saigon");
  const [artifactKind, setArtifactKind] = useState("note");
  const [pinnedAgents, setPinnedAgents] = useState<string[]>([]);
  const [connectorSettings, setConnectorSettings] = useState<Record<string, string>>({});
  const [nodes, setNodes] = useState<WorkflowNode[]>([
    { type: "trigger", title: "Khi chạy", prompt: "manual" },
    { type: "action", title: "Làm việc", prompt: "" },
  ]);
  const [dragIndex, setDragIndex] = useState<number | null>(null);

  const reload = () => {
    const key = apiKey();
    Promise.all([listAgentSkills(key), listAgentJobs(key), listWorkflows(key), listArtifacts(key), fetchMarketplace(key), listWebhooks(key), fetchPins(key)])
      .then(([nextSkills, nextJobs, nextWorkflows, nextArtifacts, nextConnectors, nextHooks, nextPins]) => {
        setPinnedAgents(nextPins.agents || []);
        setSkills(nextSkills);
        setJobs(nextJobs);
        setWorkflows(nextWorkflows);
        setArtifacts(nextArtifacts);
        setConnectors(nextConnectors);
        setWebhooks(nextHooks);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    reload();
  }, []);

  const saveAgent = async () => {
    try {
      const created = await createBuiltAgent(
        {
          description: description || body || name,
          spec: {
            ...(draftSpec || {}),
            name: draftName || name,
            instructions: draftInstructions || body || description,
            tools: draftTools ? draftTools.split(",").map((item) => item.trim()).filter(Boolean) : draftSpec?.tools,
            model: draftModel || draftSpec?.model || "workspace-default",
            successMetrics: draftMetrics
              ? draftMetrics.split(",").map((item) => item.trim()).filter(Boolean)
              : draftSpec?.successMetrics,
            permissionScope: draftScope
              ? draftScope.split(",").map((item) => item.trim()).filter(Boolean)
              : ["workspace.read", "workspace.write"],
            objectives: draftObjectives ? draftObjectives.split(",").map((item) => item.trim()).filter(Boolean) : draftSpec?.objectives,
            knowledgeSources: draftKnowledge ? draftKnowledge.split(",").map((item) => item.trim()).filter(Boolean) : draftSpec?.knowledgeSources,
            memory: draftMemory || draftSpec?.memory,
            executionLimits: executionLimitsFromDraft(draftLimits, draftSpec?.executionLimits),
            governance: draftGovernance ? { note: draftGovernance } : draftSpec?.governance,
          },
        },
        apiKey()
      );
      setNotice(`Đã lưu ${created.skill.name}`);
      setName("");
      setBody("");
      setDescription("");
      reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const saveJob = async () => {
    try {
      await createAgentJob({ prompt, schedule: schedule || undefined }, apiKey());
      setNotice("Đã tạo workflow");
      setPrompt("");
      setSchedule("");
      reload();
    } catch (e) {
      const message = e instanceof Error ? e.message : String(e);
      if (schedule && message.includes("Recurring cloud jobs require Pro")) {
        try {
          await createAgentJob({ prompt: `${schedule}: ${prompt}`.trim() }, apiKey());
          setNotice("Đã lưu việc chạy một lần. Lịch lặp trên cloud cần gói Pro. Desktop vẫn chạy lịch miễn phí.");
          setPrompt("");
          setSchedule("");
          reload();
          return;
        } catch (retryError) {
          setError(retryError instanceof Error ? retryError.message : String(retryError));
          return;
        }
      }
      setError(message);
    }
  };

  return (
    <div className="workspace-page">
      <ExperienceNav />
      <header className="workspace-head">
        <p className="pill-label">Chuyên nghiệp</p>
        <h1>Agent Builder, workflow, MCP và API</h1>
        <p>Tạo agent bằng hướng dẫn, lên lịch việc, rồi nối NARNA qua MCP hoặc API.</p>
      </header>
      {error && <p className="error">{error}</p>}
      {notice && <p className="muted">{notice}</p>}

      <section className="workspace-section" id="agents">
        <h2>Agent Builder</h2>
        <div className="workspace-form workspace-form-stack">
          <textarea
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Ví dụ: Tạo quản lý marketing nghiên cứu đối thủ và chuẩn bị báo cáo tuần"
            aria-label="Mô tả agent"
            rows={4}
          />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void draftAgent(description, apiKey())
                .then((spec) => {
                  setDraftSpec(spec);
                  setDraftName(String(spec.name || ""));
                  setDraftInstructions(String(spec.instructions || ""));
                  setDraftTools(Array.isArray(spec.tools) ? spec.tools.join(", ") : "");
                  setDraftModel(String(spec.model || ""));
                  setDraftMetrics(Array.isArray(spec.successMetrics) ? spec.successMetrics.join(", ") : "");
                  setDraftObjectives(Array.isArray(spec.objectives) ? spec.objectives.join(", ") : "");
                  setDraftKnowledge(Array.isArray(spec.knowledgeSources) ? spec.knowledgeSources.join(", ") : "");
                  setDraftMemory(String(spec.memory || ""));
                  setDraftScope(Array.isArray(spec.permissionScope) ? spec.permissionScope.join(", ") : "");
                  setDraftLimits(spec.executionLimits ? JSON.stringify(spec.executionLimits) : "");
                  setDraftGovernance(spec.governance ? JSON.stringify(spec.governance) : "");
                  setNotice("Đã tạo bản nháp. Sửa rồi lưu.");
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tạo bản nháp
          </button>
          <input value={draftName || name} onChange={(e) => setDraftName(e.target.value)} placeholder="Tên agent" aria-label="Tên agent" />
          <textarea
            value={draftInstructions || body}
            onChange={(e) => setDraftInstructions(e.target.value)}
            placeholder="Agent này làm gì, được dùng công cụ nào, và phải hỏi trước việc gì?"
            aria-label="Hướng dẫn agent"
            rows={5}
          />
          <input value={draftTools} onChange={(e) => setDraftTools(e.target.value)} placeholder="Công cụ, cách nhau bởi dấu phẩy" aria-label="Công cụ agent" />
          <input value={draftModel} onChange={(e) => setDraftModel(e.target.value)} placeholder="Model" aria-label="Model agent" />
          <input value={draftMetrics} onChange={(e) => setDraftMetrics(e.target.value)} placeholder="Tiêu chí đánh giá" aria-label="Tiêu chí đánh giá" />
          <input value={draftObjectives} onChange={(e) => setDraftObjectives(e.target.value)} placeholder="Mục tiêu, cách nhau bởi dấu phẩy" aria-label="Mục tiêu agent" />
          <input value={draftKnowledge} onChange={(e) => setDraftKnowledge(e.target.value)} placeholder="Nguồn kiến thức" aria-label="Nguồn kiến thức" />
          <input value={draftMemory} onChange={(e) => setDraftMemory(e.target.value)} placeholder="Cấu hình bộ nhớ" aria-label="Bộ nhớ agent" />
          <input value={draftScope} onChange={(e) => setDraftScope(e.target.value)} placeholder="Phạm vi quyền" aria-label="Phạm vi quyền" />
          <input value={draftLimits} onChange={(e) => setDraftLimits(e.target.value)} placeholder="Giới hạn thực thi" aria-label="Giới hạn thực thi" />
          <input value={draftGovernance} onChange={(e) => setDraftGovernance(e.target.value)} placeholder="Chính sách quản trị" aria-label="Chính sách quản trị" />
          <button type="button" className="btn btn-primary" onClick={() => void saveAgent()}>
            Lưu agent
          </button>
        </div>
        <ul className="workspace-list">
          {skills.map((skill) => (
            <li key={skill.skillId}>
              <span>{skill.name}{pinnedAgents.includes(skill.skillId) ? " · đã ghim" : ""}</span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const next = pinnedAgents.includes(skill.skillId)
                    ? pinnedAgents.filter((id) => id !== skill.skillId)
                    : [...pinnedAgents, skill.skillId];
                  void savePins({ agents: next }, apiKey()).then((pins) => setPinnedAgents(pins.agents));
                }}
              >
                {pinnedAgents.includes(skill.skillId) ? "Bỏ ghim" : "Ghim"}
              </button>
              <button type="button" className="btn btn-secondary" onClick={() => void duplicateAgent(skill.skillId, apiKey()).then(reload)}>
                Nhân bản
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void exportBuiltAgent(skill.skillId, apiKey())
                    .then((result) => {
                      const blob = new Blob([JSON.stringify(result, null, 2)], { type: "application/json" });
                      const url = URL.createObjectURL(blob);
                      const link = document.createElement("a");
                      link.href = url;
                      link.download = `${skill.name || "agent"}.json`;
                      link.click();
                      URL.revokeObjectURL(url);
                      setNotice(`Đã xuất ${skill.name}`);
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                Xuất agent
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2>Workflow</h2>
        <div className="workspace-form workspace-form-stack">
          <input value={prompt} onChange={(e) => setPrompt(e.target.value)} placeholder="Việc cần làm" aria-label="Việc cần làm" />
          <input
            value={schedule}
            onChange={(e) => setSchedule(e.target.value)}
            placeholder="Lịch, ví dụ: mỗi thứ Hai"
            aria-label="Lịch chạy"
          />
          <button type="button" className="btn btn-primary" onClick={() => void saveJob()}>
            Tạo workflow
          </button>
        </div>
        {jobs.length === 0 ? (
          <p className="muted">Chưa có workflow.</p>
        ) : (
          <ul className="workspace-list">
            {jobs.map((job) => (
              <li key={job.jobId}>{job.prompt}</li>
            ))}
          </ul>
        )}
      </section>

      <section className="workspace-section" id="workflows">
        <h2>Workflow theo bước</h2>
        <input value={nodeSchedule} onChange={(e) => setNodeSchedule(e.target.value)} placeholder="Lịch bước kích hoạt, ví dụ every monday hoặc event:task.done" aria-label="Lịch workflow" />
        <input value={nodeTimezone} onChange={(e) => setNodeTimezone(e.target.value)} placeholder="Múi giờ lịch" aria-label="Múi giờ workflow" />
        <div className="workspace-form">
          <input value={eventName} onChange={(e) => setEventName(e.target.value)} placeholder="Sự kiện, ví dụ task.done" aria-label="Sự kiện workflow" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void fireWorkflowEvent(eventName, apiKey())
                .then((result) => setNotice(`Đã chạy ${result.count} workflow theo sự kiện.`))
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Chạy theo sự kiện
          </button>
        </div>
        <div className="workspace-form workspace-form-stack">
          <input value={workflowName} onChange={(e) => setWorkflowName(e.target.value)} placeholder="Tên workflow" aria-label="Tên workflow" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void draftWorkflow(workflowName, apiKey())
                .then((draft) => {
                  setWorkflowName(draft.name);
                  setNodes(draft.nodes);
                  setNotice("Đã dựng sơ đồ từ mô tả. Sửa rồi lưu.");
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Dựng từ mô tả
          </button>
          <div className="workflow-canvas">
            {nodes.map((node, index) => (
              <div
                key={`${node.type}-${index}`}
                className="workflow-node"
                draggable
                onDragStart={() => setDragIndex(index)}
                onDragOver={(event) => event.preventDefault()}
                onDrop={() => {
                  if (dragIndex === null || dragIndex === index) return;
                  setNodes((prev) => {
                    const next = [...prev];
                    const [moved] = next.splice(dragIndex, 1);
                    next.splice(index, 0, moved);
                    return next;
                  });
                  setDragIndex(null);
                }}
              >
                <strong>{node.title}</strong>
                <select
                  value={node.type}
                  aria-label={`Loại bước ${index + 1}`}
                  onChange={(e) =>
                    setNodes((prev) => prev.map((row, i) => (i === index ? { ...row, type: e.target.value as WorkflowNode["type"] } : row)))
                  }
                >
                  <option value="trigger">Kích hoạt</option>
                  <option value="action">Hành động</option>
                  <option value="condition">Điều kiện</option>
                  <option value="approval">Duyệt</option>
                  <option value="task">Tạo việc</option>
                </select>
                <input
                  value={node.prompt}
                  aria-label={`Nội dung bước ${index + 1}`}
                  placeholder="Nội dung bước"
                  onChange={(e) => setNodes((prev) => prev.map((row, i) => (i === index ? { ...row, prompt: e.target.value } : row)))}
                />
              </div>
            ))}
          </div>
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => setNodes((prev) => [...prev, { type: "action", title: `Bước ${prev.length + 1}`, prompt: "" }])}
          >
            Thêm bước
          </button>
          <div className="workspace-form">
            <input value={edgeFrom} onChange={(e) => setEdgeFrom(e.target.value)} placeholder="Từ bước, ví dụ step_1" aria-label="Cạnh từ" />
            <input value={edgeTo} onChange={(e) => setEdgeTo(e.target.value)} placeholder="Đến bước, ví dụ step_2" aria-label="Cạnh đến" />
            <select value={edgeWhen} onChange={(e) => setEdgeWhen(e.target.value)} aria-label="Điều kiện cạnh">
              <option value="always">Luôn</option>
              <option value="true">Khi đúng</option>
              <option value="false">Khi sai</option>
            </select>
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                if (!edgeFrom || !edgeTo) return;
                setEdges((prev) => [...prev, { from: edgeFrom, to: edgeTo, when: edgeWhen }]);
                setEdgeFrom("");
                setEdgeTo("");
              }}
            >
              Nối bước
            </button>
          </div>
          {edges.map((edge) => (
            <p key={`${edge.from}-${edge.to}-${edge.when}`}>{edge.from} → {edge.to} · {edge.when}</p>
          ))}
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void createWorkflow({
                name: workflowName,
                nodes: nodes.map((node, index) => {
                  const nodeId = node.nodeId || `step_${index + 1}`;
                  if (index === 0 && node.type === "trigger") {
                    const event = nodeSchedule.startsWith("event:") ? nodeSchedule.slice(6) : node.event;
                    return { ...node, nodeId, event, timezone: nodeTimezone, schedule: event ? undefined : nodeSchedule || node.schedule, prompt: nodeSchedule || node.prompt };
                  }
                  return { ...node, nodeId };
                }),
                edges,
              }, apiKey())
                .then(() => {
                  setWorkflowName("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu workflow
          </button>
        </div>
        <ul className="workspace-list">
          {workflows.map((workflow) => (
            <li key={workflow.workflowId}>
              <strong>{workflow.name}</strong>
              <span>{workflow.status}</span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void updateWorkflow(workflow.workflowId, { nodes }, apiKey()).then(reload);
                }}
              >
                Cập nhật sơ đồ
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void runWorkflow(workflow.workflowId, apiKey())
                    .then(() => {
                      setNotice(`Đã chạy ${workflow.name}`);
                      reload();
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                Chạy
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="workspace-section" id="artifacts">
        <h2>Artifact</h2>
        {preview && <pre className="ask-context">{preview}</pre>}
        <div className="workspace-form workspace-form-stack">
          <input value={artifactTitle} onChange={(e) => setArtifactTitle(e.target.value)} placeholder="Tên artifact" aria-label="Tên artifact" />
          <textarea value={artifactText} onChange={(e) => setArtifactText(e.target.value)} placeholder="Nội dung" aria-label="Nội dung artifact" rows={4} />
          <select value={artifactKind} onChange={(e) => setArtifactKind(e.target.value)} aria-label="Loại artifact">
            <option value="note">Tài liệu</option>
            <option value="code">Mã nguồn</option>
            <option value="report">Báo cáo</option>
            <option value="dashboard">Dashboard</option>
            <option value="diagram">Sơ đồ</option>
          </select>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void saveArtifact({ title: artifactTitle, text: artifactText, kind: artifactKind }, apiKey())
                .then(() => {
                  setArtifactTitle("");
                  setArtifactText("");
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Lưu artifact
          </button>
        </div>
        <ul className="workspace-list">
          {artifacts.map((artifact) => (
            <li key={artifact.artifactId}>
              <span>{artifact.title}{artifact.sessionId ? ` · hội thoại ${artifact.sessionId}` : ""}{artifact.projectId ? ` · dự án ${artifact.projectId}` : ""}</span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void fetchArtifact(artifact.artifactId, apiKey())
                    .then((row) => {
                      if (artifact.kind === "diagram" || artifact.kind === "dashboard") {
                        const base = import.meta.env.VITE_API_URL || "";
                        const device = localStorage.getItem("narna_device_id") || "";
                        const format = artifact.kind === "diagram" ? "diagram" : "dashboard";
                        return fetch(`${base}/v1/agent/artifacts/${artifact.artifactId}/export?format=${format}`, {
                          headers: { "X-Narna-Device": device },
                        }).then(async (res) => {
                          if (!res.ok) throw new Error(await res.text());
                          setPreview(await res.text());
                        });
                      }
                      setPreview(row.text || "");
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                Xem trước
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void fetchArtifact(artifact.artifactId, apiKey())
                    .then((row) => {
                      const next = window.prompt("Sửa nội dung", row.text || "");
                      if (next == null) return;
                      return updateArtifact(artifact.artifactId, { text: next }, apiKey()).then(() => setPreview(next));
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                Sửa
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const base = import.meta.env.VITE_API_URL || "";
                  const device = localStorage.getItem("narna_device_id") || "";
                      void fetch(`${base}/v1/agent/artifacts/${artifact.artifactId}/export?format=docx`, {
                    headers: { "X-Narna-Device": device },
                  })
                    .then(async (res) => {
                      if (!res.ok) throw new Error(await res.text());
                      const blob = await res.blob();
                      const url = URL.createObjectURL(blob);
                      const link = document.createElement("a");
                      link.href = url;
                      link.download = `${artifact.title}.docx`;
                      link.click();
                      URL.revokeObjectURL(url);
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                DOCX
              </button>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const base = import.meta.env.VITE_API_URL || "";
                  const device = localStorage.getItem("narna_device_id") || "";
                  void fetch(`${base}/v1/agent/artifacts/${artifact.artifactId}/export?format=pdf`, {
                    headers: { "X-Narna-Device": device },
                  })
                    .then(async (res) => {
                      if (!res.ok) throw new Error(await res.text());
                      const blob = await res.blob();
                      const url = URL.createObjectURL(blob);
                      const link = document.createElement("a");
                      link.href = url;
                      link.download = `${artifact.title}.pdf`;
                      link.click();
                      URL.revokeObjectURL(url);
                    })
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                PDF
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className="workspace-section" id="integrations">
        <h2>Kết nối</h2>
        <p className="muted">Kết nối chỉ sẵn sàng khi đã có thông tin đăng nhập. OAuth cần client id của nhà cung cấp.</p>
        <ul className="workspace-list">
          {connectors.map((connector) => (
              <li key={connector.id}>
                {connector.name} · {connector.status}
                {!connector.ready && connector.id !== "mcp" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      void connectIntegration(connector.id, apiKey())
                        .then((result) => {
                          if (result.authorizeUrl) window.open(result.authorizeUrl, "_blank", "noopener");
                          setNotice(result.detail || (result.missing || []).join(", ") || "Chưa kết nối");
                        })
                        .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                    }}
                  >
                    Kết nối
                  </button>
                )}
                {(connector.id === "sheets" || connector.id === "docs" || connector.id === "salesforce") && (
                  <span>
                    <input
                      value={connectorSettings[connector.id] || ""}
                      onChange={(event) => setConnectorSettings((prev) => ({ ...prev, [connector.id]: event.target.value }))}
                      placeholder={connector.id === "sheets" ? "Mã bảng tính" : connector.id === "docs" ? "Mã tài liệu" : "Địa chỉ instance"}
                      aria-label={`Cài đặt ${connector.name}`}
                    />
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => {
                        const value = connectorSettings[connector.id] || "";
                        const body =
                          connector.id === "sheets"
                            ? { spreadsheetId: value }
                            : connector.id === "docs"
                              ? { documentId: value }
                              : { instanceUrl: value };
                        void saveIntegrationSettings(connector.id, body, apiKey())
                          .then(() => setNotice(`Đã lưu cài đặt ${connector.name}`))
                          .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                      }}
                    >
                      Lưu cài đặt
                    </button>
                  </span>
                )}
                {connector.ready && connector.id !== "mcp" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      void syncIntegration(connector.id, apiKey())
                        .then((result) => setNotice(result.sync.summary || result.sync.detail || result.sync.status))
                        .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                    }}
                  >
                    Đồng bộ
                  </button>
                )}
                {connector.ready && connector.id !== "mcp" && (
                  <button
                    type="button"
                    className="btn btn-secondary"
                    onClick={() => {
                      void disconnectIntegration(connector.id, apiKey())
                        .then(() => {
                          setNotice(`Đã ngắt ${connector.name}`);
                          reload();
                        })
                        .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                    }}
                  >
                    Ngắt
                  </button>
                )}
              </li>
            ))}
        </ul>
        <div className="workspace-form">
          <input value={hookName} onChange={(e) => setHookName(e.target.value)} placeholder="Tên webhook" aria-label="Tên webhook" />
          <input value={hookEvent} onChange={(e) => setHookEvent(e.target.value)} placeholder="Sự kiện workflow" aria-label="Sự kiện workflow" />
          <button
            type="button"
            className="btn btn-secondary"
            onClick={() => {
              void createWebhook({ name: hookName, event: hookEvent }, apiKey())
                .then((row) => {
                  setHookSecret(row.secret);
                  setHookName("");
                  setHookEvent("");
                  setNotice(`Webhook ${row.path} đã tạo. Gửi header X-Narna-Hook-Secret để chạy sự kiện ${row.event}.`);
                  reload();
                })
                .catch((e) => setError(e instanceof Error ? e.message : String(e)));
            }}
          >
            Tạo webhook
          </button>
        </div>
        {hookSecret && <p className="muted">Secret chỉ hiện một lần: {hookSecret}</p>}
        <ul className="workspace-list">
          {webhooks.map((hook) => (
            <li key={hook.webhookId}>{hook.name} · {hook.event} · {hook.path}</li>
          ))}
        </ul>
      </section>

      <section className="workspace-section">
        <h2>MCP và API</h2>
        <ul className="workspace-list">
          <li>
            MCP: <code>https://api.narna.org/mcp</code>
          </li>
          <li>
            API: <Link to="/docs">Tài liệu</Link> · <Link to="/sdk">SDK</Link> · <Link to="/console">Console</Link>
          </li>
        </ul>
      </section>
    </div>
  );
}

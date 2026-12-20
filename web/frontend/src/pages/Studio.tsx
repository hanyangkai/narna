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
  type WorkflowNode,
} from "../api";

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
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
  const [artifacts, setArtifacts] = useState<Array<{ artifactId: string; title: string }>>([]);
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
  const [preview, setPreview] = useState("");
  const [nodeSchedule, setNodeSchedule] = useState("");
  const [nodes, setNodes] = useState<WorkflowNode[]>([
    { type: "trigger", title: "Khi chạy", prompt: "manual" },
    { type: "action", title: "Làm việc", prompt: "" },
  ]);
  const [dragIndex, setDragIndex] = useState<number | null>(null);

  const reload = () => {
    const key = apiKey();
    Promise.all([listAgentSkills(key), listAgentJobs(key), listWorkflows(key), listArtifacts(key), fetchMarketplace(key)])
      .then(([nextSkills, nextJobs, nextWorkflows, nextArtifacts, nextConnectors]) => {
        setSkills(nextSkills);
        setJobs(nextJobs);
        setWorkflows(nextWorkflows);
        setArtifacts(nextArtifacts);
        setConnectors(nextConnectors);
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
            permissionScope: ["workspace.read", "workspace.write"],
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
          <button type="button" className="btn btn-primary" onClick={() => void saveAgent()}>
            Lưu agent
          </button>
        </div>
        <ul className="workspace-list">
          {skills.map((skill) => (
            <li key={skill.skillId}>
              <span>{skill.name}</span>
              <button type="button" className="btn btn-secondary" onClick={() => void duplicateAgent(skill.skillId, apiKey()).then(reload)}>
                Nhân bản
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
        <input value={nodeSchedule} onChange={(e) => setNodeSchedule(e.target.value)} placeholder="Lịch bước kích hoạt, ví dụ every monday" aria-label="Lịch workflow" />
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
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void createWorkflow({
                name: workflowName,
                nodes: nodes.map((node, index) =>
                  index === 0 && node.type === "trigger" ? { ...node, schedule: nodeSchedule || node.schedule, prompt: nodeSchedule || node.prompt } : node
                ),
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
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => {
              void saveArtifact({ title: artifactTitle, text: artifactText }, apiKey())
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
              <span>{artifact.title}</span>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  void fetchArtifact(artifact.artifactId, apiKey())
                    .then((row) => setPreview(row.text || ""))
                    .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                }}
              >
                Xem trước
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
              </li>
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

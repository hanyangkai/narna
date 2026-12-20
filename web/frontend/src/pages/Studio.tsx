import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import ExperienceNav from "../components/ExperienceNav";
import { createAgentJob, createAgentSkill, listAgentJobs, listAgentSkills } from "../api";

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

  const reload = () => {
    const key = apiKey();
    Promise.all([listAgentSkills(key), listAgentJobs(key)])
      .then(([nextSkills, nextJobs]) => {
        setSkills(nextSkills);
        setJobs(nextJobs);
      })
      .catch((e) => setError(e instanceof Error ? e.message : String(e)));
  };

  useEffect(() => {
    reload();
  }, []);

  const saveAgent = async () => {
    try {
      const skill = await createAgentSkill({ name, body }, apiKey());
      setNotice(`Đã lưu ${skill.name}`);
      setName("");
      setBody("");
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

      <section className="workspace-section">
        <h2>Agent Builder</h2>
        <div className="workspace-form workspace-form-stack">
          <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Tên agent" aria-label="Tên agent" />
          <textarea
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Agent này làm gì, được dùng công cụ nào, và phải hỏi trước việc gì?"
            aria-label="Hướng dẫn agent"
            rows={5}
          />
          <button type="button" className="btn btn-primary" onClick={() => void saveAgent()}>
            Lưu agent
          </button>
        </div>
        <ul className="workspace-list">
          {skills.map((skill) => (
            <li key={skill.skillId}>{skill.name}</li>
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

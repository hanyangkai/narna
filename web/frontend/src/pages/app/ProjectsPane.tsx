import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { createAgentProject, listAgentProjects, updateAgentProject, type AgentProject } from "../../api";
import { useT } from "../../i18n";

export function ProjectsPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [projects, setProjects] = useState<AgentProject[]>([]);
  const [name, setName] = useState("");
  const [goal, setGoal] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    listAgentProjects(apiKey).then(setProjects).catch((err: unknown) => setError(err instanceof Error ? err.message : t("projects.loadError")));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  const create = async (event: FormEvent) => {
    event.preventDefault();
    try {
      await createAgentProject({ name, goal }, apiKey);
      setName("");
      setGoal("");
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("projects.saveError"));
    }
  };

  return (
    <div className="app-panel">
      <div className="app-panel-inner">
        <h2>{t("projects.title")}</h2>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <form className="app-form" onSubmit={(event) => void create(event)}>
          <label>{t("projects.name")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
          <label>{t("projects.goal")}<textarea value={goal} onChange={(event) => setGoal(event.target.value)} rows={3} /></label>
          <button type="submit" className="app-card-action">{t("projects.create")}</button>
        </form>
        {projects.length === 0 && <p className="app-muted">{t("projects.empty")}</p>}
        <ul className="app-cards">
          {projects.map((project) => (
            <li key={project.projectId}>
              <Link to={`/projects/${project.projectId}`} className="app-agent-row">
                <strong>{project.name}</strong>
                <span className="app-badge">{project.status === "done" ? t("projects.done") : (project.goal || t("projects.noGoal"))}</span>
              </Link>
              {project.status !== "done" && (
                <button type="button" className="app-card-action" onClick={() => {
                  void updateAgentProject(project.projectId, { status: "done" }, apiKey).then(load).catch((err: unknown) => setError(err instanceof Error ? err.message : t("projects.saveError")));
                }}>{t("projects.markDone")}</button>
              )}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function ProjectChatBar({ apiKey, projectId }: { apiKey: string; projectId: string }) {
  const t = useT();
  const [project, setProject] = useState<AgentProject | null>(null);
  const [goal, setGoal] = useState("");
  const [instructions, setInstructions] = useState("");
  const [memory, setMemory] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    listAgentProjects(apiKey).then((rows) => {
      const row = rows.find((item) => item.projectId === projectId) || null;
      setProject(row);
      setGoal(row?.goal || "");
      setInstructions(row?.instructions || "");
    }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("projects.loadError")));
  }, [apiKey, projectId, t]);

  if (!project && !error) return <p className="app-muted">{t("projects.loading")}</p>;

  return (
    <div className="app-settings-card">
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {project && (
        <>
          <form className="app-form" onSubmit={(event) => {
            event.preventDefault();
            const notes = [...(project.memory || []).map((item) => ({ text: typeof item === "string" ? item : String(item.text || "") })), ...(memory.trim() ? [{ text: memory.trim() }] : [])];
            void updateAgentProject(projectId, { goal, instructions, memory: notes }, apiKey)
              .then((row) => { setProject(row); setMemory(""); })
              .catch((err: unknown) => setError(err instanceof Error ? err.message : t("projects.saveError")));
          }}>
          <p><strong>{project.name}</strong></p>
          <label>{t("projects.goal")}<textarea value={goal} onChange={(event) => setGoal(event.target.value)} rows={2} /></label>
          <label>{t("projects.instructions")}<textarea value={instructions} onChange={(event) => setInstructions(event.target.value)} rows={2} /></label>
          <label>{t("projects.memory")}<input value={memory} onChange={(event) => setMemory(event.target.value)} /></label>
          <button type="submit" className="app-card-action">{t("projects.save")}</button>
          </form>
          {(project.memory || []).length > 0 && (
            <ul>{(project.memory || []).map((item, index) => <li key={index}>{typeof item === "string" ? item : item.text}</li>)}</ul>
          )}
        </>
      )}
    </div>
  );
}

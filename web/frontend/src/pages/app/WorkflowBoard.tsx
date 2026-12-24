import { FormEvent, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  createWorkflow,
  draftWorkflow,
  fireWorkflowEvent,
  listWorkflows,
  runWorkflow,
  updateWorkflow,
  type WorkflowNode,
  type WorkflowRecord,
} from "../../api";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

type StartWhen = "manual" | "hourly" | "daily" | "monday" | "event";
type StepType = "action" | "task" | "condition" | "approval";

type DraftStep = {
  key: string;
  type: StepType;
  title: string;
  prompt: string;
};

const STEP_TYPES: StepType[] = ["action", "task", "condition", "approval"];
const STARTS: StartWhen[] = ["manual", "hourly", "daily", "monday", "event"];

function paneError(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail;
  } catch {
    return raw;
  }
  return raw || "The request failed.";
}

function newKey(): string {
  return `step-${Math.random().toString(36).slice(2, 9)}`;
}

function blankStep(type: StepType = "action"): DraftStep {
  return { key: newKey(), type, title: "", prompt: "" };
}

function browserZone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Saigon";
  } catch {
    return "Asia/Saigon";
  }
}

function zoneChoices(current: string): string[] {
  return Array.from(new Set([current, "Asia/Saigon", "UTC", "Asia/Bangkok", "Asia/Tokyo", "Europe/London", "America/New_York"].filter(Boolean)));
}

function startFromNode(node?: WorkflowNode): { when: StartWhen; eventName: string; timezone: string } {
  const schedule = String(node?.schedule || "").toLowerCase();
  const eventName = String(node?.event || "");
  const timezone = String(node?.timezone || browserZone());
  if (eventName || String(node?.prompt || "").startsWith("event:")) {
    return { when: "event", eventName: eventName || String(node?.prompt || "").split(":")[1] || "", timezone };
  }
  if (schedule.includes("hour") || String(node?.prompt || "").toLowerCase().includes("hour")) return { when: "hourly", eventName: "", timezone };
  if (schedule.includes("monday") || schedule.includes("thứ hai") || schedule.includes("weekly")) return { when: "monday", eventName: "", timezone };
  if (schedule.includes("daily") || schedule.includes("mỗi ngày") || schedule.includes("every day")) return { when: "daily", eventName: "", timezone };
  return { when: "manual", eventName: "", timezone };
}

function stepsFromWorkflow(row: WorkflowRecord): DraftStep[] {
  const nodes = row.nodes || [];
  const steps = nodes.filter((node) => node.type !== "trigger").map((node) => ({
    key: node.nodeId || newKey(),
    type: (STEP_TYPES.includes(node.type as StepType) ? node.type : "action") as StepType,
    title: node.title || "",
    prompt: node.contains || node.prompt || "",
  }));
  return steps.length ? steps : [blankStep()];
}

function scheduleValue(when: StartWhen): string {
  if (when === "hourly") return "hourly";
  if (when === "daily") return "daily";
  if (when === "monday") return "every monday";
  return "";
}

function buildNodes(when: StartWhen, eventName: string, timezone: string, steps: DraftStep[], startTitle: string): { nodes: WorkflowNode[]; edges: Array<{ from: string; to: string; when: string }> } {
  const trigger: WorkflowNode = {
    nodeId: "step_1",
    type: "trigger",
    title: startTitle,
    prompt: when === "event" ? `event:${eventName.trim()}` : scheduleValue(when) || "manual",
    schedule: scheduleValue(when) || undefined,
    event: when === "event" ? eventName.trim() : undefined,
    timezone: when === "hourly" || when === "daily" || when === "monday" ? timezone : undefined,
  };
  const nodes: WorkflowNode[] = [trigger];
  steps.forEach((step, index) => {
    const prompt = step.prompt.trim();
    nodes.push({
      nodeId: `step_${index + 2}`,
      type: step.type,
      title: (step.title.trim() || prompt).slice(0, 80),
      prompt,
      contains: step.type === "condition" ? prompt.slice(0, 120) : undefined,
    });
  });
  const edges = nodes.slice(0, -1).map((node, index) => ({ from: String(node.nodeId), to: String(nodes[index + 1].nodeId), when: "always" }));
  return { nodes, edges };
}

function statusLabel(t: (key: TranslationKey) => string, status?: string): string {
  const key = `workflow.status.${status || "idle"}`;
  const known = ["workflow.status.idle", "workflow.status.saved", "workflow.status.running", "workflow.status.done", "workflow.status.failed", "workflow.status.error", "workflow.status.waiting_approval"];
  return known.includes(key) ? t(key as TranslationKey) : (status || t("workflow.status.idle"));
}

function outputText(t: (key: TranslationKey) => string, output: { type?: string; answer?: string; error?: string }): string {
  if (output.error) return output.error;
  const answer = output.answer || "";
  if (output.type === "trigger") {
    if (answer === "daily") return t("workflow.when.daily");
    if (answer === "hourly") return t("workflow.when.hourly");
    if (answer === "every monday") return t("workflow.when.monday");
    if (answer === "manual") return t("workflow.when.manual");
    if (answer && answer !== "manual") return `${t("workflow.when.event")}: ${answer}`;
  }
  if (answer === "matched") return t("workflow.matched");
  if (answer === "skipped") return t("workflow.skipped");
  if (answer === "waiting for approval") return t("workflow.status.waiting_approval");
  return answer;
}

function formatWhen(value?: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function WorkflowBoard({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [rows, setRows] = useState<WorkflowRecord[]>([]);
  const [name, setName] = useState("");
  const [when, setWhen] = useState<StartWhen>("manual");
  const [eventName, setEventName] = useState("");
  const [timezone, setTimezone] = useState(browserZone);
  const [steps, setSteps] = useState<DraftStep[]>([blankStep()]);
  const [description, setDescription] = useState("");
  const [editingId, setEditingId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const zones = useMemo(() => zoneChoices(timezone), [timezone]);

  const reload = () => listWorkflows(apiKey).then(setRows);

  useEffect(() => {
    reload().catch((err) => setError(paneError(err)));
  }, [apiKey]);

  const resetForm = () => {
    setName("");
    setWhen("manual");
    setEventName("");
    setTimezone(browserZone());
    setSteps([blankStep()]);
    setDescription("");
    setEditingId("");
  };

  const startEdit = (row: WorkflowRecord) => {
    const trigger = (row.nodes || []).find((node) => node.type === "trigger");
    const start = startFromNode(trigger);
    setEditingId(row.workflowId);
    setName(row.name);
    setWhen(start.when);
    setEventName(start.eventName);
    setTimezone(start.timezone || row.timezone || browserZone());
    setSteps(stepsFromWorkflow(row));
    setError(null);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const applyDraft = async () => {
    if (description.trim().length < 8) return;
    setBusy("draft");
    setError(null);
    try {
      const draft = await draftWorkflow(description.trim(), apiKey);
      const trigger = (draft.nodes || []).find((node) => node.type === "trigger");
      const start = startFromNode(trigger);
      setName(draft.name || description.trim().slice(0, 80));
      setWhen(start.when);
      setEventName(start.eventName);
      setSteps(stepsFromWorkflow({ workflowId: "draft", name: draft.name, nodes: draft.nodes }));
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const save = async (event: FormEvent) => {
    event.preventDefault();
    const usable = steps.filter((step) => step.prompt.trim());
    if (!name.trim() || usable.length === 0) {
      setError(t("workflow.needStep"));
      return;
    }
    if (!usable.some((step) => step.type === "action" || step.type === "task")) {
      setError(t("workflow.needWork"));
      return;
    }
    if (when === "event" && !eventName.trim()) {
      setError(t("workflow.needEvent"));
      return;
    }
    const built = buildNodes(when, eventName, timezone, usable, t("workflow.startTitle"));
    setBusy("save");
    setError(null);
    try {
      if (editingId) await updateWorkflow(editingId, { name: name.trim(), nodes: built.nodes, edges: built.edges }, apiKey);
      else await createWorkflow({ name: name.trim(), nodes: built.nodes, edges: built.edges }, apiKey);
      resetForm();
      await reload();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const run = async (row: WorkflowRecord) => {
    setBusy(row.workflowId);
    setError(null);
    try {
      if (row.eventName) await fireWorkflowEvent(row.eventName, apiKey);
      else await runWorkflow(row.workflowId, apiKey);
      await reload();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const moveStep = (index: number, direction: -1 | 1) => {
    const next = index + direction;
    if (next < 0 || next >= steps.length) return;
    const copy = steps.slice();
    const [item] = copy.splice(index, 1);
    copy.splice(next, 0, item);
    setSteps(copy);
  };

  return (
    <div className="app-workflow">
      <p className="app-muted">{t("workflow.lead")}</p>
      <ol className="app-workflow-guide">
        <li><span>1</span>{t("workflow.guideStart")}</li>
        <li><span>2</span>{t("workflow.guideSteps")}</li>
        <li><span>3</span>{t("workflow.guideSave")}</li>
        <li><span>4</span>{t("workflow.guideRun")}</li>
      </ol>

      <form className="app-workflow-form" onSubmit={(event) => void save(event)}>
        <section className="app-workflow-stage">
          <h3>{editingId ? t("workflow.editTitle") : t("workflow.createTitle")}</h3>
          <label>
            {t("workflow.describe")}
            <textarea value={description} onChange={(event) => setDescription(event.target.value)} rows={2} placeholder={t("workflow.describeHint")} />
          </label>
          <button type="button" className="app-card-action" disabled={busy === "draft" || description.trim().length < 8} onClick={() => void applyDraft()}>
            {busy === "draft" ? t("workflow.drafting") : t("workflow.fillSteps")}
          </button>
          <p className="app-muted">{t("workflow.draftNote")}</p>
        </section>

        <section className="app-workflow-stage">
          <h3><span>1</span>{t("workflow.guideStart")}</h3>
          <label>{t("company.routineName")}<input value={name} onChange={(event) => setName(event.target.value)} required /></label>
          <fieldset className="app-workflow-when">
            <legend>{t("workflow.when")}</legend>
            {STARTS.map((option) => (
              <label key={option} className={when === option ? "is-on" : ""}>
                <input type="radio" name="workflow-when" checked={when === option} onChange={() => setWhen(option)} />
                {t(`workflow.when.${option}` as TranslationKey)}
              </label>
            ))}
          </fieldset>
          {(when === "hourly" || when === "daily" || when === "monday") && (
            <label>
              {t("workflow.timezone")}
              <select value={timezone} onChange={(event) => setTimezone(event.target.value)}>
                {zones.map((zone) => <option key={zone} value={zone}>{zone}</option>)}
              </select>
            </label>
          )}
          {when === "event" && (
            <label>{t("workflow.eventName")}<input value={eventName} onChange={(event) => setEventName(event.target.value)} placeholder={t("workflow.eventHint")} required /></label>
          )}
          <p className="app-muted">{t(`workflow.whenNote.${when}` as TranslationKey)}</p>
        </section>

        <section className="app-workflow-stage">
          <h3><span>2</span>{t("workflow.guideSteps")}</h3>
          <p className="app-muted">{t("workflow.stepsLead")}</p>
          <ol className="app-workflow-steps">
            {steps.map((step, index) => (
              <li key={step.key}>
                <div className="app-workflow-step-head">
                  <strong>{t("workflow.step")} {index + 1}</strong>
                  <div className="app-workflow-step-tools">
                    <button type="button" className="app-card-action app-card-action-ghost" disabled={index === 0} onClick={() => moveStep(index, -1)}>{t("workflow.up")}</button>
                    <button type="button" className="app-card-action app-card-action-ghost" disabled={index === steps.length - 1} onClick={() => moveStep(index, 1)}>{t("workflow.down")}</button>
                    <button type="button" className="app-card-action app-card-action-ghost" disabled={steps.length === 1} onClick={() => setSteps(steps.filter((item) => item.key !== step.key))}>{t("workflow.remove")}</button>
                  </div>
                </div>
                <label>
                  {t("workflow.stepType")}
                  <select value={step.type} onChange={(event) => setSteps(steps.map((item) => item.key === step.key ? { ...item, type: event.target.value as StepType } : item))}>
                    {STEP_TYPES.map((type) => <option key={type} value={type}>{t(`workflow.type.${type}` as TranslationKey)}</option>)}
                  </select>
                </label>
                <p className="app-muted">{t(`workflow.typeNote.${step.type}` as TranslationKey)}</p>
                <label>{t("workflow.stepTitle")}<input value={step.title} onChange={(event) => setSteps(steps.map((item) => item.key === step.key ? { ...item, title: event.target.value } : item))} /></label>
                <label>
                  {step.type === "condition" ? t("workflow.contains") : t("workflow.instruction")}
                  <textarea value={step.prompt} onChange={(event) => setSteps(steps.map((item) => item.key === step.key ? { ...item, prompt: event.target.value } : item))} rows={3} required />
                </label>
              </li>
            ))}
          </ol>
          <button type="button" className="app-card-action" onClick={() => setSteps([...steps, blankStep()])}>{t("workflow.addStep")}</button>
        </section>

        <section className="app-workflow-stage">
          <h3><span>3</span>{t("workflow.guideSave")}</h3>
          <p className="app-muted">{t("workflow.saveLead")}</p>
          <div className="app-workflow-actions">
            <button type="submit" className="app-card-action app-card-action-primary" disabled={busy === "save"}>{busy === "save" ? t("workflow.saving") : editingId ? t("workflow.update") : t("company.saveRoutine")}</button>
            {editingId && <button type="button" className="app-card-action" onClick={resetForm}>{t("workflow.cancelEdit")}</button>}
          </div>
        </section>
      </form>

      {error && <p className="app-error-inline" role="alert">{error}</p>}

      <section className="app-workflow-stage">
        <h3><span>4</span>{t("workflow.guideRun")}</h3>
        <p className="app-muted">{t("workflow.savedLead")}</p>
        {rows.length === 0 && !error && <p className="app-muted">{t("company.routinesEmpty")}</p>}
        <ul className="app-workflow-list">
          {rows.map((row) => {
            const trigger = (row.nodes || []).find((node) => node.type === "trigger");
            const start = startFromNode(trigger);
            const visible = (row.nodes || []).filter((node) => node.type !== "trigger");
            const last = row.runs?.[row.runs.length - 1];
            const locked = row.status === "running" || row.status === "waiting_approval";
            return (
              <li key={row.workflowId} className="app-workflow-card">
                <div className="app-workflow-card-head">
                  <div>
                    <strong>{row.name}</strong>
                    <p>{statusLabel(t, row.status)}</p>
                  </div>
                  <div className="app-workflow-actions">
                    <button type="button" className="app-card-action app-card-action-primary" disabled={busy === row.workflowId || row.status === "running"} onClick={() => void run(row)}>
                      {busy === row.workflowId ? t("company.running") : row.eventName ? t("workflow.runEvent") : t("company.run")}
                    </button>
                    <button type="button" className="app-card-action" disabled={locked} onClick={() => startEdit(row)}>{t("workflow.edit")}</button>
                  </div>
                </div>
                <dl className="app-workflow-meta">
                  <div><dt>{t("workflow.when")}</dt><dd>{start.when === "event" ? `${t("workflow.when.event")}: ${row.eventName || start.eventName}` : t(`workflow.when.${start.when}` as TranslationKey)}</dd></div>
                  {(row.timezone || start.timezone) && start.when !== "manual" && start.when !== "event" && <div><dt>{t("workflow.timezone")}</dt><dd>{row.timezone || start.timezone}</dd></div>}
                  {row.nextRunAt && <div><dt>{t("workflow.nextRun")}</dt><dd>{formatWhen(row.nextRunAt)}</dd></div>}
                </dl>
                <ol className="app-workflow-saved-steps">
                  {visible.map((node, index) => (
                    <li key={node.nodeId || `${row.workflowId}-${index}`}>
                      <span>{index + 1}</span>
                      <div>
                        <strong>{node.title || t("workflow.step")}</strong>
                        <em>{t(`workflow.type.${(STEP_TYPES.includes(node.type as StepType) ? node.type : "action")}` as TranslationKey)}</em>
                        <p>{node.contains || node.prompt}</p>
                      </div>
                    </li>
                  ))}
                </ol>
                {row.status === "waiting_approval" && (
                  <p className="app-workflow-wait">{t("workflow.waiting")} <Link to="/companies">{t("workflow.openApprovals")}</Link></p>
                )}
                <div className="app-workflow-result">
                  <h4>{t("workflow.lastRun")}</h4>
                  {!last && <p className="app-muted">{t("workflow.noRun")}</p>}
                  {last && (
                    <>
                      <p>{statusLabel(t, last.status)}{last.finishedAt ? ` · ${formatWhen(last.finishedAt)}` : ""}</p>
                      <ol>
                        {(last.outputs || []).map((output, index) => (
                          <li key={`${row.workflowId}-out-${index}`}>
                            <strong>{output.title || output.type || t("workflow.step")}</strong>
                            <span>{outputText(t, output)}</span>
                          </li>
                        ))}
                      </ol>
                    </>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>
    </div>
  );
}

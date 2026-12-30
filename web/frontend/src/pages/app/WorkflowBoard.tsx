import { FormEvent, lazy, Suspense, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  arriveWorkflow,
  createWorkflow,
  decideApproval,
  deleteWorkflow,
  draftWorkflow,
  fireWorkflowEvent,
  listWorkflows,
  runWorkflow,
  updateWorkflow,
  type WorkflowNode,
  type WorkflowRecord,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";
import { ShopRoutines } from "./ShopRoutines";

const SortableList = lazy(() => import("../../components/dnd/SortableList")) as typeof import("../../components/dnd/SortableList").default;

type StartWhen = "manual" | "hourly" | "daily" | "weekdays" | "monday" | "once" | "location" | "event";
type StepType = "action" | "task" | "condition" | "approval";

type DraftStep = {
  key: string;
  type: StepType;
  title: string;
  prompt: string;
  shopData?: string | null;
};

const STEP_TYPES: StepType[] = ["action", "task", "condition", "approval"];
const STARTS: StartWhen[] = ["manual", "hourly", "daily", "weekdays", "monday", "once", "location", "event"];
const TIMED: StartWhen[] = ["daily", "weekdays", "monday", "once"];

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

function clockFrom(text: string): string {
  const match = text.match(/\b([01]?\d|2[0-3]):([0-5]\d)\b/);
  if (!match) return "09:00";
  return `${match[1].padStart(2, "0")}:${match[2]}`;
}

function startFromNode(node?: WorkflowNode): {
  when: StartWhen;
  eventName: string;
  timezone: string;
  clock: string;
  onceAt: string;
  place: string;
  latitude: string;
  longitude: string;
} {
  const schedule = String(node?.schedule || node?.prompt || "").toLowerCase();
  const eventName = String(node?.event || "");
  const timezone = String(node?.timezone || browserZone());
  const clock = clockFrom(schedule);
  const onceMatch = schedule.match(/once\s+(\d{4}-\d{2}-\d{2})\s+(\d{2}:\d{2})/);
  const base = {
    eventName: "",
    timezone,
    clock,
    onceAt: onceMatch ? `${onceMatch[1]}T${onceMatch[2]}` : "",
    place: String(node?.place || ""),
    latitude: node?.latitude == null ? "" : String(node.latitude),
    longitude: node?.longitude == null ? "" : String(node.longitude),
  };
  if (eventName || String(node?.prompt || "").startsWith("event:")) {
    return { ...base, when: "event", eventName: eventName || String(node?.prompt || "").split(":")[1] || "" };
  }
  if (schedule.startsWith("location:") || node?.place) return { ...base, when: "location", place: base.place || schedule.split(":")[1] || "" };
  if (schedule.startsWith("once ")) return { ...base, when: "once" };
  if (schedule.includes("hour")) return { ...base, when: "hourly" };
  if (schedule.includes("weekday") || schedule.includes("ngày trong tuần")) return { ...base, when: "weekdays" };
  if (schedule.includes("monday") || schedule.includes("thứ hai") || schedule.includes("weekly")) return { ...base, when: "monday" };
  if (schedule.includes("daily") || schedule.includes("mỗi ngày") || schedule.includes("every day")) return { ...base, when: "daily" };
  return { ...base, when: "manual" };
}

function stepsFromWorkflow(row: WorkflowRecord): DraftStep[] {
  const nodes = row.nodes || [];
  const steps = nodes.filter((node) => node.type !== "trigger").map((node) => ({
    key: node.nodeId || newKey(),
    type: (STEP_TYPES.includes(node.type as StepType) ? node.type : "action") as StepType,
    title: node.title || "",
    prompt: node.contains || node.prompt || "",
    shopData: node.shopData,
  }));
  return steps.length ? steps : [blankStep()];
}

function scheduleValue(when: StartWhen, clock: string, onceAt: string, place: string): string {
  if (when === "hourly") return "hourly";
  if (when === "daily") return `daily ${clock}`;
  if (when === "weekdays") return `weekdays ${clock}`;
  if (when === "monday") return `every monday ${clock}`;
  if (when === "once") return onceAt ? `once ${onceAt.replace("T", " ")}` : "";
  if (when === "location") return place.trim() ? `location:${place.trim()}` : "";
  return "";
}

function buildNodes(
  when: StartWhen,
  eventName: string,
  timezone: string,
  clock: string,
  onceAt: string,
  place: string,
  latitude: string,
  longitude: string,
  steps: DraftStep[],
  startTitle: string,
): { nodes: WorkflowNode[]; edges: Array<{ from: string; to: string; when: string }> } {
  const schedule = scheduleValue(when, clock, onceAt, place);
  const trigger: WorkflowNode = {
    nodeId: "step_1",
    type: "trigger",
    title: startTitle,
    prompt: when === "event" ? `event:${eventName.trim()}` : schedule || "manual",
    schedule: schedule || undefined,
    event: when === "event" ? eventName.trim() : undefined,
    timezone: when === "hourly" || TIMED.includes(when) ? timezone : undefined,
    place: when === "location" ? place.trim() : undefined,
    latitude: when === "location" && latitude ? Number(latitude) : undefined,
    longitude: when === "location" && longitude ? Number(longitude) : undefined,
    radiusMeters: when === "location" ? 200 : undefined,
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
      shopData: step.type === "action" ? step.shopData || undefined : undefined,
    });
  });
  const edges = nodes.slice(0, -1).map((node, index) => ({ from: String(node.nodeId), to: String(nodes[index + 1].nodeId), when: "always" }));
  return { nodes, edges };
}

function statusLabel(t: (key: TranslationKey) => string, status?: string, paused?: boolean): string {
  if (paused) return t("workflow.status.paused");
  const key = `workflow.status.${status || "idle"}`;
  const known = ["workflow.status.idle", "workflow.status.saved", "workflow.status.running", "workflow.status.done", "workflow.status.failed", "workflow.status.error", "workflow.status.waiting_approval", "workflow.status.denied", "workflow.status.paused"];
  return known.includes(key) ? t(key as TranslationKey) : (status || t("workflow.status.idle"));
}

function startLabel(t: (key: TranslationKey) => string, row: WorkflowRecord): string {
  const trigger = (row.nodes || []).find((node) => node.type === "trigger");
  const start = startFromNode(trigger);
  if (start.when === "event") return `${t("workflow.when.event")}: ${row.eventName || start.eventName}`;
  if (start.when === "location") return `${t("workflow.when.location")}: ${row.locationPlace || start.place}`;
  if (start.when === "hourly" || start.when === "manual") return t(`workflow.when.${start.when}` as TranslationKey);
  if (start.when === "once") return `${t("workflow.when.once")} ${start.onceAt.replace("T", " ")}`;
  return `${t(`workflow.when.${start.when}` as TranslationKey)} ${start.clock}`;
}

function outputText(t: (key: TranslationKey) => string, output: { type?: string; answer?: string; error?: string; blockedReason?: string | null }): string {
  if (output.error) return output.error;
  if (output.blockedReason) {
    return output.blockedReason.startsWith("No live model answered") ? t("workflow.noLiveResult") : output.blockedReason;
  }
  const answer = output.answer || "";
  if (output.type === "trigger") return answer;
  if (answer === "matched") return t("workflow.matched");
  if (answer === "skipped") return t("workflow.skipped");
  if (answer === "waiting for approval") return t("workflow.status.waiting_approval");
  if (answer === "denied") return t("workflow.status.denied");
  return answer;
}

function formatWhen(value?: string, timeZone?: string): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return date.toLocaleString(undefined, timeZone ? { timeZone } : undefined);
  } catch {
    return date.toLocaleString();
  }
}

function distanceMeters(lat1: number, lon1: number, lat2: number, lon2: number): number {
  const toRad = (value: number) => (value * Math.PI) / 180;
  const dLat = toRad(lat2 - lat1);
  const dLon = toRad(lon2 - lon1);
  const a = Math.sin(dLat / 2) ** 2 + Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
  return 6371000 * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

export function WorkflowBoard({ apiKey, companyId }: { apiKey: string; companyId?: string }) {
  const t = useT();
  const [rows, setRows] = useState<WorkflowRecord[]>([]);
  const [name, setName] = useState("");
  const [when, setWhen] = useState<StartWhen>("manual");
  const [eventName, setEventName] = useState("");
  const [timezone, setTimezone] = useState(browserZone);
  const [clock, setClock] = useState("09:00");
  const [onceAt, setOnceAt] = useState("");
  const [place, setPlace] = useState("");
  const [latitude, setLatitude] = useState("");
  const [longitude, setLongitude] = useState("");
  const [sources, setSources] = useState("");
  const [boundaries, setBoundaries] = useState("");
  const [steps, setSteps] = useState<DraftStep[]>([blankStep()]);
  const [description, setDescription] = useState("");
  const [editingId, setEditingId] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [locationNote, setLocationNote] = useState("");
  const [builderOpen, setBuilderOpen] = useState(false);
  const zones = useMemo(() => zoneChoices(timezone), [timezone]);
  const upcoming = useMemo(
    () => rows.filter((row) => row.nextRunAt && !row.paused).slice().sort((a, b) => String(a.nextRunAt).localeCompare(String(b.nextRunAt))),
    [rows],
  );

  const reload = () => listWorkflows(apiKey, companyId).then(setRows);

  useEffect(() => {
    reload().catch((err) => setError(paneError(err)));
  }, [apiKey, companyId]);

  useEffect(() => {
    const watched = rows.filter((row) => row.locationPlace && !row.paused && row.location?.latitude != null && row.location?.longitude != null);
    if (!watched.length || !navigator.geolocation) {
      setLocationNote(watched.length ? t("workflow.locationUnsupported") : "");
      return;
    }
    const watch = navigator.geolocation.watchPosition(
      (position) => {
        setLocationNote(t("workflow.locationWatching"));
        for (const row of watched) {
          const lat = Number(row.location?.latitude);
          const lng = Number(row.location?.longitude);
          const radius = Number(row.location?.radiusMeters || 200);
          const inside = distanceMeters(position.coords.latitude, position.coords.longitude, lat, lng) <= radius;
          const key = `narna-location-${row.workflowId}`;
          const wasInside = sessionStorage.getItem(key) === "1";
          sessionStorage.setItem(key, inside ? "1" : "0");
          if (inside && !wasInside && row.status !== "running") {
            void arriveWorkflow(row.workflowId, apiKey).then(() => reload()).catch((err) => setError(paneError(err)));
          }
        }
      },
      () => setLocationNote(t("workflow.locationDenied")),
      { enableHighAccuracy: true, maximumAge: 15000 },
    );
    return () => navigator.geolocation.clearWatch(watch);
  }, [rows, apiKey, companyId, t]);

  const resetForm = () => {
    setName("");
    setWhen("manual");
    setEventName("");
    setTimezone(browserZone());
    setClock("09:00");
    setOnceAt("");
    setPlace("");
    setLatitude("");
    setLongitude("");
    setSources("");
    setBoundaries("");
    setSteps([blankStep()]);
    setDescription("");
    setEditingId("");
    setBuilderOpen(false);
  };

  const startEdit = (row: WorkflowRecord) => {
    const trigger = (row.nodes || []).find((node) => node.type === "trigger");
    const start = startFromNode(trigger);
    setEditingId(row.workflowId);
    setName(row.name);
    setWhen(start.when);
    setEventName(start.eventName);
    setTimezone(start.timezone || row.timezone || browserZone());
    setClock(start.clock);
    setOnceAt(start.onceAt);
    setPlace(start.place || row.locationPlace || "");
    setLatitude(start.latitude);
    setLongitude(start.longitude);
    setSources(row.sources || "");
    setBoundaries(row.boundaries || "");
    setSteps(stepsFromWorkflow(row));
    setError(null);
    setBuilderOpen(true);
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
      setClock(start.clock);
      setOnceAt(start.onceAt);
      setPlace(start.place);
      setSources(draft.sources || "");
      setBoundaries(draft.boundaries || "");
      setSteps(stepsFromWorkflow({ workflowId: "draft", name: draft.name, nodes: draft.nodes }));
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const useHere = () => {
    if (!navigator.geolocation) {
      setError(t("workflow.locationUnsupported"));
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setLatitude(String(position.coords.latitude));
        setLongitude(String(position.coords.longitude));
        setError(null);
      },
      () => setError(t("workflow.locationDenied")),
    );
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
    if (when === "once" && !onceAt) {
      setError(t("workflow.needOnce"));
      return;
    }
    if (when === "location" && (!place.trim() || !latitude || !longitude)) {
      setError(t("workflow.needLocation"));
      return;
    }
    const built = buildNodes(when, eventName, timezone, clock, onceAt, place, latitude, longitude, usable, t("workflow.startTitle"));
    setBusy("save");
    setError(null);
    try {
      if (editingId) {
        await updateWorkflow(editingId, { name: name.trim(), nodes: built.nodes, edges: built.edges, sources: sources.trim(), boundaries: boundaries.trim() }, apiKey);
      } else {
        await createWorkflow({ name: name.trim(), nodes: built.nodes, edges: built.edges, companyId, sources: sources.trim(), boundaries: boundaries.trim() }, apiKey);
      }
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

  const pause = async (row: WorkflowRecord) => {
    setBusy(row.workflowId);
    setError(null);
    try {
      await updateWorkflow(row.workflowId, { paused: !row.paused }, apiKey);
      await reload();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const remove = async (row: WorkflowRecord) => {
    if (!window.confirm(t("workflow.confirmDelete"))) return;
    setBusy(row.workflowId);
    setError(null);
    try {
      await deleteWorkflow(row.workflowId, apiKey);
      if (editingId === row.workflowId) resetForm();
      await reload();
    } catch (err) {
      setError(paneError(err));
    } finally {
      setBusy("");
    }
  };

  const decide = async (row: WorkflowRecord, decision: "approve" | "deny") => {
    if (!row.pendingApprovalId) return;
    setBusy(row.workflowId);
    setError(null);
    try {
      await decideApproval(row.pendingApprovalId, decision, apiKey);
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
      {companyId && <p className="app-muted">{t("workflow.companyScope")}</p>}
      <p><Link to="/">{t("workflow.commandHint")}</Link></p>
      <ol className="app-workflow-guide">
        <li><span>1</span>{t("workflow.guideCommand")}</li>
        <li><span>2</span>{t("workflow.guideAuto")}</li>
        <li><span>3</span>{t("workflow.guideResult")}</li>
      </ol>

      {error && <p className="app-error-inline" role="alert">{error}</p>}

      {!companyId && <ShopRoutines apiKey={apiKey} savedCount={rows.length} onSaved={() => { reload().catch((err) => setError(paneError(err))); }} />}

      <section className="app-workflow-stage">
        <h3>{t("workflow.upcoming")}</h3>
        {upcoming.length === 0 && <p className="app-muted">{t("workflow.upcomingEmpty")}</p>}
        <ul className="app-workflow-upcoming">
          {upcoming.map((row) => (
            <li key={`up-${row.workflowId}`}>
              <strong>{row.name}</strong>
              <span>{formatWhen(row.nextRunAt, row.timezone)}</span>
            </li>
          ))}
        </ul>
        {locationNote && <p className="app-muted">{locationNote}</p>}
      </section>

      <section className="app-workflow-stage">
        <h3>{t("workflow.savedTitle")}</h3>
        <p className="app-muted">{t("workflow.savedLead")}</p>
        {rows.length === 0 && !error && <p className="app-muted">{companyId ? t("workflow.companyEmpty") : t("company.routinesEmpty")}</p>}
        <ul className="app-workflow-list">
          {rows.map((row) => {
            const visible = (row.nodes || []).filter((node) => node.type !== "trigger");
            const last = row.runs?.[row.runs.length - 1];
            const locked = row.status === "running" || row.status === "waiting_approval" || Boolean(row.paused);
            return (
              <li key={row.workflowId} className="app-workflow-card">
                <div className="app-workflow-card-head">
                  <div>
                    <strong>{row.name}</strong>
                    <p>{statusLabel(t, row.status, row.paused)}</p>
                  </div>
                  <div className="app-workflow-actions">
                    <button type="button" className="app-card-action app-card-action-primary" disabled={busy === row.workflowId || row.status === "running" || Boolean(row.paused)} onClick={() => void run(row)}>
                      {busy === row.workflowId ? t("company.running") : row.eventName ? t("workflow.runEvent") : t("company.run")}
                    </button>
                    <button type="button" className="app-card-action" disabled={locked} onClick={() => startEdit(row)}>{t("workflow.edit")}</button>
                    <button type="button" className="app-card-action" disabled={busy === row.workflowId || row.status === "running"} onClick={() => void pause(row)}>{row.paused ? t("workflow.resume") : t("workflow.pause")}</button>
                    <button type="button" className="app-card-action" disabled={busy === row.workflowId || row.status === "running"} onClick={() => void remove(row)}>{t("workflow.delete")}</button>
                  </div>
                </div>
                <dl className="app-workflow-meta">
                  <div><dt>{t("workflow.when")}</dt><dd>{startLabel(t, row)}</dd></div>
                  {row.timezone && <div><dt>{t("workflow.timezone")}</dt><dd>{row.timezone}</dd></div>}
                  {row.nextRunAt && !row.paused && <div><dt>{t("workflow.nextRun")}</dt><dd>{formatWhen(row.nextRunAt, row.timezone)}</dd></div>}
                  {row.sources && <div><dt>{t("workflow.sources")}</dt><dd>{row.sources}</dd></div>}
                  {row.boundaries && <div><dt>{t("workflow.boundaries")}</dt><dd>{row.boundaries}</dd></div>}
                  {row.sessionId && <div><dt>{t("workflow.chat")}</dt><dd><Link to={`/chat/${row.sessionId}`}>{t("workflow.openChat")}</Link></dd></div>}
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
                  <div className="app-workflow-wait">
                    <p>{t("workflow.waiting")}</p>
                    <button type="button" className="app-card-action app-card-action-primary" disabled={busy === row.workflowId} onClick={() => void decide(row, "approve")}>{t("workflow.approve")}</button>
                    <button type="button" className="app-card-action" disabled={busy === row.workflowId} onClick={() => void decide(row, "deny")}>{t("workflow.deny")}</button>
                  </div>
                )}
                <div className="app-workflow-result">
                  <h4>{t("workflow.lastRun")}</h4>
                  {!last && <p className="app-muted">{t("workflow.noRun")}</p>}
                  {last && (
                    <>
                      <p>{statusLabel(t, last.status)}{last.finishedAt ? ` · ${formatWhen(last.finishedAt, row.timezone)}` : ""}</p>
                      <ol>
                        {(last.outputs || []).filter((output) => output.type !== "trigger").map((output, index) => (
                          <li key={`${row.workflowId}-out-${index}`}>
                            <strong>{output.title || output.type || t("workflow.step")}</strong>
                            <div className="app-routine-preview"><AskMarkdown source={outputText(t, output)} /></div>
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

      <button type="button" className="app-card-action" onClick={() => setBuilderOpen((value) => !value)}>
        {builderOpen ? t("workflow.hideBuilder") : t("workflow.showBuilder")}
      </button>

      {builderOpen && <form className="app-workflow-form" onSubmit={(event) => void save(event)}>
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
          {TIMED.includes(when) && when !== "once" && (
            <label>{t("workflow.clock")}<input type="time" value={clock} onChange={(event) => setClock(event.target.value || "09:00")} required /></label>
          )}
          {when === "once" && (
            <label>{t("workflow.onceAt")}<input type="datetime-local" value={onceAt} onChange={(event) => setOnceAt(event.target.value)} required /></label>
          )}
          {(when === "hourly" || TIMED.includes(when)) && (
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
          {when === "location" && (
            <>
              <label>{t("workflow.place")}<input value={place} onChange={(event) => setPlace(event.target.value)} required /></label>
              <button type="button" className="app-card-action" onClick={useHere}>{t("workflow.useHere")}</button>
              <p className="app-muted">{latitude && longitude ? `${latitude}, ${longitude}` : t("workflow.locationNeedPin")}</p>
            </>
          )}
          <p className="app-muted">{t(`workflow.whenNote.${when}` as TranslationKey)}</p>
        </section>

        <section className="app-workflow-stage">
          <h3><span>2</span>{t("workflow.guideSteps")}</h3>
          <p className="app-muted">{t("workflow.stepsLead")}</p>
          <label>{t("workflow.sources")}<textarea value={sources} onChange={(event) => setSources(event.target.value)} rows={2} placeholder={t("workflow.sourcesHint")} /></label>
          <label>{t("workflow.boundaries")}<textarea value={boundaries} onChange={(event) => setBoundaries(event.target.value)} rows={2} placeholder={t("workflow.boundariesHint")} /></label>
          <Suspense fallback={<p className="app-muted">{t("workflow.loadingSteps")}</p>}>
            <SortableList
              className="app-workflow-steps"
              items={steps}
              idOf={(step) => step.key}
              onReorder={setSteps}
              handleLabel={t("workflow.drag")}
              render={(step, index) => (
                <>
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
                    <textarea value={step.prompt} onChange={(event) => setSteps(steps.map((item) => item.key === step.key ? { ...item, prompt: event.target.value } : item))} rows={3} required readOnly={Boolean(step.shopData)} />
                    {step.shopData ? <small className="app-muted">{t("shopRoutine.fixedStep")}</small> : null}
                  </label>
                </>
              )}
            />
          </Suspense>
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
      </form>}
    </div>
  );
}

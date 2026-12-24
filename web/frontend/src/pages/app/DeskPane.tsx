import { FormEvent, useEffect, useState } from "react";
import {
  createGoal,
  createProductImage,
  decideRunApproval,
  forgetScopedMemory,
  listGoals,
  listRuns,
  listScopedMemory,
  loadMachine,
  loadOwnerChannels,
  loadRunNotifyPrefs,
  saveRunNotifyPrefs,
  saveScopedMemory,
  updateGoal,
  updateScopedMemory,
  watchBrowser,
  type BrowserWatch,
  type MachineStatus,
  type OwnerChannels,
  type RunsBoard,
  type WorkspaceGoal,
} from "../../api";
import { useT } from "../../i18n";

export function DeskPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [board, setBoard] = useState<RunsBoard | null>(null);
  const [goals, setGoals] = useState<WorkspaceGoal[]>([]);
  const [memories, setMemories] = useState<Array<{ memoryId: string; category: string; text: string }>>([]);
  const [browser, setBrowser] = useState<BrowserWatch | null>(null);
  const [machine, setMachine] = useState<MachineStatus | null>(null);
  const [channels, setChannels] = useState<OwnerChannels | null>(null);
  const [channel, setChannel] = useState("");
  const [deliverTo, setDeliverTo] = useState("");
  const [goalTitle, setGoalTitle] = useState("");
  const [memoryText, setMemoryText] = useState("");
  const [imagePrompt, setImagePrompt] = useState("");
  const [images, setImages] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    Promise.all([
      listRuns(apiKey),
      listGoals(apiKey),
      listScopedMemory(apiKey),
      watchBrowser(apiKey),
      loadMachine(apiKey),
      loadOwnerChannels(apiKey),
      loadRunNotifyPrefs(apiKey),
    ]).then(([runs, goalRows, memoryRows, watch, machineRow, channelRow, prefs]) => {
      setBoard(runs);
      setGoals(goalRows);
      setMemories(memoryRows);
      setBrowser(watch);
      setMachine(machineRow);
      setChannels(channelRow);
      setChannel(prefs.channel || "");
      setDeliverTo(prefs.deliverTo || "");
    }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("desk.loadError")));
  };

  useEffect(() => { load(); }, [apiKey]);

  const onGoal = (event: FormEvent) => {
    event.preventDefault();
    createGoal({ title: goalTitle }, apiKey).then(() => { setGoalTitle(""); load(); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("desk.loadError")));
  };

  const onMemory = (event: FormEvent) => {
    event.preventDefault();
    saveScopedMemory({ category: "user", text: memoryText }, apiKey).then(() => { setMemoryText(""); load(); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("desk.loadError")));
  };

  const onImage = (event: FormEvent) => {
    event.preventDefault();
    createProductImage(imagePrompt, apiKey).then((result) => setImages(result.images || [])).catch((err: unknown) => setError(err instanceof Error ? err.message : t("desk.loadError")));
  };

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide">
        <h2>{t("desk.title")}</h2>
        <p className="app-muted">{t("desk.lead")}</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}

        <section>
          <h3>{t("desk.decide")}</h3>
          {(board?.groups.decide || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>
            {(board?.groups.decide || []).map((item) => (
              <li key={`${item.source}-${item.approvalId}`}>
                <p>{item.content || item.action}</p>
                <button type="button" className="app-card-action" onClick={() => {
                  void decideRunApproval(String(item.approvalId), apiKey, item.source === "shop" ? { shopId: item.shopId, approve: true } : undefined).then(load);
                }}>{t("runs.approve")}</button>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.working")}</h3>
          {(board?.groups.working || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>{(board?.groups.working || []).map((run) => <li key={run.runId}>{run.goal || run.runId} · {run.status}</li>)}</ul>
          <h3>{t("desk.upcoming")}</h3>
          {(board?.groups.upcoming || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>{(board?.groups.upcoming || []).map((job) => <li key={job.jobId}>{job.prompt}</li>)}</ul>
        </section>

        <section>
          <h3>{t("desk.goals")}</h3>
          <form className="app-form" onSubmit={onGoal}>
            <label>{t("desk.goalTitle")}<input value={goalTitle} onChange={(event) => setGoalTitle(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("desk.addGoal")}</button>
          </form>
          <ul>
            {goals.map((goal) => (
              <li key={goal.goalId}>
                <p><strong>{goal.title}</strong> · {goal.status || "open"}{goal.progress ? ` · ${goal.progress}` : ""}</p>
                {goal.status !== "done" && (
                  <button type="button" className="app-card-action" onClick={() => { void updateGoal(goal.goalId, { status: "done" }, apiKey).then(load); }}>{t("desk.markDone")}</button>
                )}
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.memory")}</h3>
          <form className="app-form" onSubmit={onMemory}>
            <label>{t("desk.memoryText")}<input value={memoryText} onChange={(event) => setMemoryText(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("desk.saveMemory")}</button>
          </form>
          <ul>
            {memories.map((row) => (
              <li key={row.memoryId}>
                <p>{row.text}</p>
                <button type="button" className="app-card-action" onClick={() => {
                  const next = window.prompt(t("desk.editMemory"), row.text);
                  if (next) void updateScopedMemory(row.memoryId, next, apiKey).then(load);
                }}>{t("desk.edit")}</button>
                <button type="button" className="app-card-action" onClick={() => { void forgetScopedMemory(row.memoryId, apiKey).then(load); }}>{t("desk.forget")}</button>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.browser")}</h3>
          {!browser?.open && <p className="app-muted">{t("desk.browserClosed")}</p>}
          {browser?.open && (
            <>
              <p>{browser.title || browser.url}</p>
              {browser.image && <img className="app-browser-shot" alt={browser.title || t("desk.browser")} src={`data:image/png;base64,${browser.image}`} />}
            </>
          )}
        </section>

        <section>
          <h3>{t("desk.notify")}</h3>
          <p className="app-muted">
            {channels?.telegramConfigured ? t("desk.telegramReady") : t("desk.telegramOff")}
            {" · "}
            {channels?.whatsappConfigured ? t("desk.whatsappReady") : t("desk.whatsappOff")}
            {" · "}
            {channels?.zaloConnected ? `${t("desk.zaloReady")} ${channels.zaloName}` : t("desk.zaloOff")}
          </p>
          <form className="app-form" onSubmit={(event) => {
            event.preventDefault();
            saveRunNotifyPrefs(apiKey, channel, deliverTo).catch((err: unknown) => setError(err instanceof Error ? err.message : t("desk.loadError")));
          }}>
            <label>{t("runs.notify")}
              <select value={channel} onChange={(event) => setChannel(event.target.value)}>
                <option value="">{t("runs.none")}</option>
                <option value="email">{t("runs.email")}</option>
                <option value="telegram">{t("runs.telegram")}</option>
                <option value="whatsapp">{t("desk.whatsapp")}</option>
                <option value="zalo">{t("desk.zalo")}</option>
              </select>
            </label>
            <label>{t("runs.notifyTo")}<input value={deliverTo} onChange={(event) => setDeliverTo(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("runs.notifySave")}</button>
          </form>
        </section>

        <section>
          <h3>{t("desk.image")}</h3>
          <form className="app-form" onSubmit={onImage}>
            <label>{t("desk.imagePrompt")}<input value={imagePrompt} onChange={(event) => setImagePrompt(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("desk.makeImage")}</button>
          </form>
          {images.map((src) => <img key={src.slice(0, 48)} className="app-browser-shot" alt={t("desk.image")} src={src} />)}
        </section>

        <section>
          <h3>{t("desk.machine")}</h3>
          <p>{machine?.note}</p>
          <p className="app-muted">{t("desk.sandbox")}: {machine?.sandbox.mode || "—"} · {machine?.sandbox.memory || "—"} · {machine?.sandbox.cpus || "—"}</p>
        </section>
      </div>
    </div>
  );
}

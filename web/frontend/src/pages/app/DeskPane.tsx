import { FormEvent, useEffect, useState } from "react";
import {
  actBrowser,
  bindOwnerChannel,
  cancelWorkRun,
  createGoal,
  createProductImage,
  decideRunApproval,
  deleteAgentJob,
  forgetScopedMemory,
  listGoals,
  listRuns,
  listScopedMemory,
  loadMachine,
  loadOwnerChannels,
  loadRunNotifyPrefs,
  runShopReview,
  saveRunNotifyPrefs,
  saveScopedMemory,
  takeoverBrowser,
  updateGoal,
  updateScopedMemory,
  watchBrowser,
  type BrowserWatch,
  type MachineStatus,
  type OwnerChannels,
  type RunApproval,
  type RunsBoard,
  type WorkspaceGoal,
} from "../../api";
import { usePolling } from "../../hooks/usePolling";
import { useT } from "../../i18n";
import { approvalText, statusWord } from "../../lib/steps";

function when(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function fail(err: unknown, fallback: string): string {
  const raw = err instanceof Error ? err.message : String(err || "");
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail;
  } catch {
    return raw || fallback;
  }
  return raw || fallback;
}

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
  const [editingId, setEditingId] = useState("");
  const [editText, setEditText] = useState("");
  const [progress, setProgress] = useState<Record<string, string>>({});
  const [notice, setNotice] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [bindNote, setBindNote] = useState("");
  const [typed, setTyped] = useState("");
  const [review, setReview] = useState("");
  const [pageUrl, setPageUrl] = useState("https://example.com");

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
      setGoals(goalRows.filter((goal) => !goal.companyId));
      setMemories(memoryRows);
      setBrowser(watch);
      setMachine(machineRow);
      setChannels(channelRow);
      setChannel(prefs.channel || "");
      setDeliverTo(prefs.deliverTo || "");
      setProgress(Object.fromEntries(goalRows.map((goal) => [goal.goalId, goal.progress || ""])));
    }).catch((err: unknown) => setError(fail(err, t("desk.loadError"))));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  // Only what changes on its own is polled. The rest reloads after an action or on Refresh.
  usePolling(() => listRuns(apiKey).then(setBoard), 10000);
  usePolling(() => watchBrowser(apiKey).then(setBrowser), 3000, Boolean(browser?.open));

  const run = (work: Promise<unknown>) => {
    setBusy(true);
    setError(null);
    work.then(() => load()).catch((err: unknown) => setError(fail(err, t("desk.loadError")))).finally(() => setBusy(false));
  };

  const onGoal = (event: FormEvent) => {
    event.preventDefault();
    if (!goalTitle.trim()) return;
    run(createGoal({ title: goalTitle }, apiKey).then(() => setGoalTitle("")));
  };

  const onMemory = (event: FormEvent) => {
    event.preventDefault();
    if (!memoryText.trim()) return;
    run(saveScopedMemory({ category: "user", text: memoryText }, apiKey).then(() => setMemoryText("")));
  };

  const onImage = (event: FormEvent) => {
    event.preventDefault();
    if (!imagePrompt.trim()) return;
    setBusy(true);
    setError(null);
    createProductImage(imagePrompt, apiKey)
      .then((result) => setImages(result.images || []))
      .catch((err: unknown) => setError(fail(err, t("desk.loadError"))))
      .finally(() => setBusy(false));
  };

  const decide = (item: RunApproval, decision: "approve" | "deny") => {
    run(decideRunApproval(String(item.approvalId), apiKey, item.source === "shop" ? { shopId: item.shopId, approve: decision === "approve" } : undefined, decision));
  };

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide">
        <h2>{t("desk.title")}</h2>
        <p className="app-muted">{t("desk.lead")}</p>
        <button type="button" className="app-card-action" onClick={() => load()}>{t("desk.refresh")}</button>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        {notice && <p className="app-muted" role="status">{notice}</p>}

        <section>
          <h3>{t("desk.decide")}</h3>
          {(board?.groups.decide || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>
            {(board?.groups.decide || []).map((item) => (
              <li key={`${item.source}-${item.approvalId}`}>
                <p>{approvalText(t, item)}</p>
                {item.detail ? <p className="app-approval-detail">{item.detail}</p> : null}
                <button type="button" className="app-card-action" disabled={busy} onClick={() => decide(item, "approve")}>{t("runs.approve")}</button>
                <button type="button" className="app-card-action" disabled={busy} onClick={() => decide(item, "deny")}>{t("runs.deny")}</button>
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.working")}</h3>
          {(board?.groups.working || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>
            {(board?.groups.working || []).map((runRow) => (
              <li key={runRow.runId}>
                <p>{runRow.title || runRow.goal} · {statusWord(t, runRow.status)}</p>
                <button type="button" className="app-card-action" disabled={busy} onClick={() => run(cancelWorkRun(runRow.runId, apiKey))}>{t("desk.cancel")}</button>
              </li>
            ))}
          </ul>
          <h3>{t("desk.upcoming")}</h3>
          {(board?.groups.upcoming || []).length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>
            {(board?.groups.upcoming || []).map((job) => (
              <li key={job.jobId}>
                <p>{job.prompt}{job.nextRunAt ? ` · ${when(job.nextRunAt)}` : ""}</p>
                {job.jobId && <button type="button" className="app-card-action" disabled={busy} onClick={() => run(deleteAgentJob(job.jobId || "", apiKey))}>{t("desk.cancel")}</button>}
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.goals")}</h3>
          <p className="app-muted">{t("desk.goalsLead")}</p>
          <form className="app-form" onSubmit={onGoal}>
            <label>{t("desk.goalTitle")}<input value={goalTitle} onChange={(event) => setGoalTitle(event.target.value)} /></label>
            <button type="submit" className="app-card-action" disabled={busy}>{t("desk.addGoal")}</button>
          </form>
          {goals.length === 0 && <p className="app-muted">{t("desk.empty")}</p>}
          <ul>
            {goals.map((goal) => (
              <li key={goal.goalId}>
                <p><strong>{goal.title}</strong> · {goal.status || "open"}{goal.target ? ` · ${goal.target}` : ""}</p>
                {goal.status !== "done" && (
                  <form className="app-form" onSubmit={(event) => {
                    event.preventDefault();
                    run(updateGoal(goal.goalId, { progress: progress[goal.goalId] || "" }, apiKey));
                  }}>
                    <label>{t("desk.progress")}<input value={progress[goal.goalId] || ""} onChange={(event) => setProgress((current) => ({ ...current, [goal.goalId]: event.target.value }))} /></label>
                    <button type="submit" className="app-card-action" disabled={busy}>{t("desk.saveProgress")}</button>
                    <button type="button" className="app-card-action" disabled={busy} onClick={() => run(updateGoal(goal.goalId, { status: "done" }, apiKey))}>{t("desk.markDone")}</button>
                  </form>
                )}
                {goal.progress ? <p className="app-muted">{goal.progress}</p> : null}
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.memory")}</h3>
          <form className="app-form" onSubmit={onMemory}>
            <label>{t("desk.memoryText")}<input value={memoryText} onChange={(event) => setMemoryText(event.target.value)} /></label>
            <button type="submit" className="app-card-action" disabled={busy}>{t("desk.saveMemory")}</button>
          </form>
          <ul>
            {memories.map((row) => (
              <li key={row.memoryId}>
                {editingId === row.memoryId ? (
                  <form className="app-form" onSubmit={(event) => {
                    event.preventDefault();
                    if (!editText.trim()) return;
                    run(updateScopedMemory(row.memoryId, editText, apiKey).then(() => setEditingId("")));
                  }}>
                    <label>{t("desk.editMemory")}<input value={editText} onChange={(event) => setEditText(event.target.value)} /></label>
                    <button type="submit" className="app-card-action" disabled={busy}>{t("desk.saveMemory")}</button>
                    <button type="button" className="app-card-action" onClick={() => setEditingId("")}>{t("desk.cancelEdit")}</button>
                  </form>
                ) : (
                  <>
                    <p>{row.text}</p>
                    <button type="button" className="app-card-action" onClick={() => { setEditingId(row.memoryId); setEditText(row.text); }}>{t("desk.edit")}</button>
                    <button type="button" className="app-card-action" disabled={busy} onClick={() => run(forgetScopedMemory(row.memoryId, apiKey))}>{t("desk.forget")}</button>
                  </>
                )}
              </li>
            ))}
          </ul>
        </section>

        <section>
          <h3>{t("desk.shopReview")}</h3>
          <p className="app-muted">{t("desk.shopReviewLead")}</p>
          <button type="button" className="app-card-action" disabled={busy} onClick={() => {
            setBusy(true);
            setError(null);
            runShopReview(apiKey).then((result) => { setReview(result.report.text); load(); }).catch((err: unknown) => setError(fail(err, t("desk.loadError")))).finally(() => setBusy(false));
          }}>{t("desk.shopReview")}</button>
          {review ? <pre className="app-muted">{review}</pre> : null}
        </section>

        <section>
          <h3>{t("desk.browser")}</h3>
          <p className="app-muted">{t("desk.browserLive")}</p>
          <button type="button" className="app-card-action" onClick={() => load()}>{t("desk.refreshBrowser")}</button>
          <form className="app-form" onSubmit={(event) => {
            event.preventDefault();
            if (!pageUrl.trim()) return;
            run(actBrowser(apiKey, { action: "navigate", url: pageUrl.trim() }).then((watch) => setBrowser(watch)));
          }}>
            <label>{t("desk.openPage")}<input value={pageUrl} onChange={(event) => setPageUrl(event.target.value)} /></label>
            <button type="submit" className="app-card-action" disabled={busy}>{t("desk.openPage")}</button>
          </form>
          {!browser?.open && <p className="app-muted">{t("desk.browserClosed")}</p>}
          {browser?.open && (
            <>
              <p>{browser.title || browser.url}</p>
              {browser.url && browser.title ? <p className="app-muted">{browser.url}</p> : null}
              <button type="button" className="app-card-action" disabled={busy} onClick={() => run(takeoverBrowser(apiKey, !browser.takeover).then((watch) => setBrowser(watch)))}>
                {browser.takeover ? t("desk.handBack") : t("desk.takeOver")}
              </button>
              {browser.image && (
                <img
                  className={`app-browser-shot ${browser.takeover ? "is-live" : ""}`}
                  alt={browser.title || t("desk.browser")}
                  src={`data:image/png;base64,${browser.image}`}
                  onClick={(event) => {
                    if (!browser.takeover) return;
                    const image = event.currentTarget;
                    const rect = image.getBoundingClientRect();
                    const x = Math.round((event.clientX - rect.left) * (browser.width || image.naturalWidth) / rect.width);
                    const y = Math.round((event.clientY - rect.top) * (browser.height || image.naturalHeight) / rect.height);
                    run(actBrowser(apiKey, { action: "click", x, y }).then((watch) => setBrowser(watch)));
                  }}
                />
              )}
              {browser.takeover ? (
                <form className="app-form" onSubmit={(event) => {
                  event.preventDefault();
                  if (!typed.trim()) return;
                  run(actBrowser(apiKey, { action: "type", text: typed }).then((watch) => { setBrowser(watch); setTyped(""); }));
                }}>
                  <label>{t("desk.typeBrowser")}<input value={typed} onChange={(event) => setTyped(event.target.value)} /></label>
                  <button type="submit" className="app-card-action" disabled={busy}>{t("desk.sendKeys")}</button>
                </form>
              ) : null}
            </>
          )}
        </section>

        <section>
          <h3>{t("desk.notify")}</h3>
          <p className="app-muted">
            {channels?.telegramConfigured ? t("desk.telegramReady") : `${t("desk.telegramOff")}${channels?.telegramMissing?.length ? ` (${channels.telegramMissing.join(", ")})` : ""}`}
            {" · "}
            {channels?.whatsappConfigured ? t("desk.whatsappReady") : `${t("desk.whatsappOff")}${channels?.whatsappMissing?.length ? ` (${channels.whatsappMissing.join(", ")})` : ""}`}
            {" · "}
            {channels?.zaloConnected
              ? `${t("desk.zaloReady")} ${channels.zaloName}`
              : `${t("desk.zaloOff")}${channels?.zaloMissing?.length ? ` (${channels.zaloMissing.join(", ")})` : ""}`}
          </p>
          <form className="app-form" onSubmit={(event) => {
            event.preventDefault();
            setError(null);
            saveRunNotifyPrefs(apiKey, channel, deliverTo)
              .then(() => setNotice(t("desk.noticeSaved")))
              .catch((err: unknown) => setError(fail(err, t("desk.loadError"))));
          }}>
            <label>{t("runs.notify")}
              <select value={channel} onChange={(event) => setChannel(event.target.value)}>
                <option value="">{t("runs.none")}</option>
                <option value="email">{t("runs.email")}</option>
                <option value="telegram" disabled={channels != null && !channels.telegramConfigured}>{t("runs.telegram")}</option>
                <option value="whatsapp" disabled={channels != null && !channels.whatsappConfigured}>{t("desk.whatsapp")}</option>
                <option value="zalo" disabled={channels != null && !channels.zaloConnected}>{t("desk.zalo")}</option>
              </select>
            </label>
            <label>{t("runs.notifyTo")}<input value={deliverTo} onChange={(event) => setDeliverTo(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("runs.notifySave")}</button>
          </form>
          <p className="app-muted">{t("desk.bindHint")}</p>
          <button type="button" className="app-card-action" disabled={channels != null && !channels.telegramConfigured} onClick={() => {
            bindOwnerChannel(apiKey, "telegram").then((row) => setBindNote(row.instruction)).catch((err: unknown) => setError(fail(err, t("desk.loadError"))));
          }}>{t("desk.bindTelegram")}</button>
          <button type="button" className="app-card-action" disabled={channels != null && !channels.whatsappConfigured} onClick={() => {
            bindOwnerChannel(apiKey, "whatsapp").then((row) => setBindNote(row.instruction)).catch((err: unknown) => setError(fail(err, t("desk.loadError"))));
          }}>{t("desk.bindWhatsapp")}</button>
          {channels?.bound?.telegram ? <p className="app-muted">Telegram · {channels.bound.telegram}</p> : null}
          {channels?.bound?.whatsapp ? <p className="app-muted">WhatsApp · {channels.bound.whatsapp}</p> : null}
          {bindNote ? <p role="status">{bindNote}</p> : null}
        </section>

        <section>
          <h3>{t("desk.image")}</h3>
          <form className="app-form" onSubmit={onImage}>
            <label>{t("desk.imagePrompt")}<input value={imagePrompt} onChange={(event) => setImagePrompt(event.target.value)} /></label>
            <button type="submit" className="app-card-action" disabled={busy}>{t("desk.makeImage")}</button>
          </form>
          {images.map((src) => <img key={src.slice(0, 48)} className="app-browser-shot" alt={t("desk.image")} src={src} />)}
        </section>

        <section>
          <h3>{t("desk.machine")}</h3>
          <p>{t("desk.machineNote")}</p>
          <p className="app-muted">{t("desk.sandbox")}: {machine?.sandbox.mode || "—"} · {machine?.sandbox.memory || "—"} · {machine?.sandbox.cpus || "—"} · {t("desk.sandboxMax")}: {machine?.sandbox.max ?? "—"}</p>
        </section>
      </div>
    </div>
  );
}

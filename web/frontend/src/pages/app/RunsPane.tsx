import { FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { cancelWorkRun, decideRunApproval, deleteAgentJob, listRuns, loadOwnerChannels, loadRunNotifyPrefs, saveRunNotifyPrefs, type OwnerChannels, type RunsBoard } from "../../api";
import { useT } from "../../i18n";

function when(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

export function RunsPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [board, setBoard] = useState<RunsBoard | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [channel, setChannel] = useState("");
  const [deliverTo, setDeliverTo] = useState("");
  const [channels, setChannels] = useState<OwnerChannels | null>(null);

  const load = () => {
    listRuns(apiKey).then(setBoard).catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
  };

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 8000);
    loadRunNotifyPrefs(apiKey).then((prefs) => {
      setChannel(prefs.channel || "");
      setDeliverTo(prefs.deliverTo || "");
    }).catch(() => undefined);
    loadOwnerChannels(apiKey).then(setChannels).catch(() => undefined);
    return () => window.clearInterval(timer);
  }, [apiKey]);

  const sourceLabel = (source: string) => {
    if (source === "company") return t("runs.sourceCompany");
    if (source === "shop") return t("runs.sourceShop");
    return t("runs.sourceChat");
  };

  const statusLabel = (status?: string) => {
    const key = `runs.status.${status || ""}`;
    const known = ["runs.status.failed", "runs.status.error", "runs.status.done", "runs.status.running", "runs.status.waiting_approval", "runs.status.delegated", "runs.status.cancelled", "runs.status.canceled", "runs.status.needs_human"];
    return known.includes(key) ? t(key as "runs.status.failed") : (status || t("runs.unknown"));
  };

  const savePrefs = (event: FormEvent) => {
    event.preventDefault();
    saveRunNotifyPrefs(apiKey, channel, deliverTo).catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
  };

  if (!board && !error) return <p className="app-muted">{t("runs.loading")}</p>;

  return (
    <div className="app-panel">
      <div className="app-panel-inner">
        <h2>{t("runs.title")}</h2>
        <p className="app-muted">{t("runs.lead")}</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <form className="app-form" onSubmit={savePrefs}>
          <label>{t("runs.notify")}
            <select value={channel} onChange={(event) => setChannel(event.target.value)} aria-label={t("runs.notifyChannel")}>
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
        <section>
          <h3>{t("runs.decide")}</h3>
          {(board?.groups.decide || []).length === 0 && <p className="app-muted">{t("runs.emptyDecide")}</p>}
          <ul>
            {(board?.groups.decide || []).map((item) => (
              <li key={`${item.source}-${item.approvalId}`}>
                <p><strong>{sourceLabel(String(item.source))}</strong> · {item.requestedBy || t("runs.unknown")} · {item.action}</p>
                <p>{item.content || item.target}</p>
                <p className="app-muted">{t("runs.destination")}: {item.destination || item.target || "—"} · {t("runs.risk")}: {item.risk ?? "—"}</p>
                <button type="button" className="app-card-action" onClick={() => {
                  void decideRunApproval(String(item.approvalId), apiKey, item.source === "shop" ? { shopId: item.shopId, approve: true } : undefined, "approve")
                    .then(load)
                    .catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
                }}>{t("runs.approve")}</button>
                <button type="button" className="app-card-action" onClick={() => {
                  void decideRunApproval(String(item.approvalId), apiKey, item.source === "shop" ? { shopId: item.shopId, approve: false } : undefined, "deny")
                    .then(load)
                    .catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
                }}>{t("runs.deny")}</button>
              </li>
            ))}
          </ul>
        </section>
        <section>
          <h3>{t("runs.working")}</h3>
          {(board?.groups.working || []).length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <ul>{(board?.groups.working || []).map((run) => (
            <li key={run.runId}>
              <p>{run.goal || run.runId} · {statusLabel(run.status)}</p>
              <button type="button" className="app-card-action" onClick={() => {
                void cancelWorkRun(run.runId, apiKey).then(load).catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
              }}>{t("runs.cancel")}</button>
            </li>
          ))}</ul>
        </section>
        <section>
          <h3>{t("runs.upcoming")}</h3>
          {(board?.groups.upcoming || []).length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <ul>{(board?.groups.upcoming || []).map((job) => (
            <li key={job.jobId}>
              <p>{job.prompt}{job.nextRunAt ? ` · ${when(job.nextRunAt)}` : ""}</p>
              {job.jobId && <button type="button" className="app-card-action" onClick={() => {
                void deleteAgentJob(job.jobId || "", apiKey).then(load).catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
              }}>{t("runs.cancel")}</button>}
            </li>
          ))}</ul>
        </section>
        <section>
          <h3>{t("runs.finished")}</h3>
          {(board?.groups.finished || []).length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <ul>{(board?.groups.finished || []).map((run) => (
            <li key={run.runId}>
              <p>{run.goal || run.runId} · {statusLabel(run.status)}</p>
              {run.answer && <p className="app-muted">{t("runs.result")}: {run.answer.slice(0, 280)}</p>}
              {run.sessionId && <Link to={`/chat/${run.sessionId}`}>{t("runs.openChat")}</Link>}
            </li>
          ))}</ul>
        </section>
      </div>
    </div>
  );
}

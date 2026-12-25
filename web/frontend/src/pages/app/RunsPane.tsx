import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { cancelWorkRun, decideRunApproval, deleteAgentJob, listRuns, type RunsBoard } from "../../api";
import { usePolling } from "../../hooks/usePolling";
import { useT } from "../../i18n";
import { approvalText, statusWord } from "../../lib/steps";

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

  const load = () => {
    listRuns(apiKey).then(setBoard).catch((err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError")));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  usePolling(() => listRuns(apiKey).then(setBoard), 10000);

  const sourceLabel = (source: string) => {
    if (source === "company") return t("runs.sourceCompany");
    if (source === "shop") return t("runs.sourceShop");
    return t("runs.sourceChat");
  };

  const statusLabel = (status?: string) => statusWord(t, status);

  if (!board && !error) return <p className="app-muted">{t("runs.loading")}</p>;

  // Work that waits for an answer is listed once, under decisions.
  const waiting = (board?.groups.decide || []).length > 0;
  const working = (board?.groups.working || []).filter((run) => !waiting || run.status !== "waiting_approval");

  return (
    <div className="app-panel">
      <div className="app-panel-inner">
        <h2>{t("runs.title")}</h2>
        <p className="app-muted">{t("runs.lead")} <Link to="/notifications">{t("runs.notify")}</Link></p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <section>
          <h3>{t("runs.decide")}</h3>
          {(board?.groups.decide || []).length === 0 && <p className="app-muted">{t("runs.emptyDecide")}</p>}
          <ul>
            {(board?.groups.decide || []).map((item) => (
              <li key={`${item.source}-${item.approvalId}`}>
                <p><strong>{sourceLabel(String(item.source))}</strong> · {approvalText(t, item)}</p>
                {item.detail ? <p className="app-approval-detail">{item.detail}</p> : null}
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
          {working.length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <ul>{working.map((run) => (
            <li key={run.runId}>
              <p>{run.title || run.goal} · {statusLabel(run.status)}</p>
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
              <p>{run.title || run.goal} · {statusLabel(run.status)}</p>
              {run.answer && <p className="app-muted">{t("runs.result")}: {run.answer.slice(0, 280)}</p>}
              {run.sessionId && <Link to={`/chat/${run.sessionId}`}>{t("runs.openChat")}</Link>}
            </li>
          ))}</ul>
        </section>
      </div>
    </div>
  );
}

import { useEffect, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Link } from "react-router-dom";
import { cancelWorkRun, decideRunApproval, deleteAgentJob, listRuns, type RunsBoard } from "../../api";
import { EASE } from "../../components/fx/easing";
import { Num } from "../../components/fx/Num";
import { usePolling } from "../../hooks/usePolling";
import { useT } from "../../i18n";
import { approvalText, statusWord } from "../../lib/steps";

function when(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function RunList({ children }: { children: ReactNode }) {
  return <ul className="app-run-list"><AnimatePresence initial={false}>{children}</AnimatePresence></ul>;
}

/** Rows slide to their new place when work moves on, so a change is seen and not guessed. */
function RunRow({ children }: { children: ReactNode }) {
  return (
    <motion.li layout="position" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, x: 24 }} transition={{ duration: 0.3, ease: [...EASE] }}>
      {children}
    </motion.li>
  );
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

  const fail = (err: unknown) => setError(err instanceof Error ? err.message : t("runs.loadError"));
  const decide = board?.groups.decide || [];
  const upcoming = board?.groups.upcoming || [];
  const finished = board?.groups.finished || [];
  const answer = (item: (typeof decide)[number], approve: boolean) => {
    void decideRunApproval(String(item.approvalId), apiKey, item.source === "shop" ? { shopId: item.shopId, approve } : undefined, approve ? "approve" : "deny").then(load).catch(fail);
  };
  const counters = [
    { id: "runs-decide", label: t("runs.decide"), count: decide.length, tone: "warn" },
    { id: "runs-working", label: t("runs.working"), count: working.length, tone: "live" },
    { id: "runs-upcoming", label: t("runs.upcoming"), count: upcoming.length, tone: "" },
    { id: "runs-finished", label: t("runs.finished"), count: finished.length, tone: "" },
  ];

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide app-runs">
        <p className="app-muted">{t("runs.lead")} <Link to="/notifications">{t("runs.notify")}</Link></p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <div className="app-run-counters">
          {counters.map((row) => (
            <a key={row.id} href={`#${row.id}`} className={row.count > 0 && row.tone ? `is-${row.tone}` : undefined}>
              <strong><Num value={row.count} /></strong>
              <span>{row.label}</span>
            </a>
          ))}
        </div>
        <section id="runs-decide">
          <h3>{t("runs.decide")}</h3>
          {decide.length === 0 && <p className="app-muted">{t("runs.emptyDecide")}</p>}
          <RunList>
            {decide.map((item) => (
              <RunRow key={`${item.source}-${item.approvalId}`}>
                <div><p>{approvalText(t, item)}</p><small className="app-muted">{sourceLabel(String(item.source))}</small></div>
                <div className="app-card-actions">
                  <button type="button" className="app-card-action app-card-action-primary" onClick={() => answer(item, true)}>{t("runs.approve")}</button>
                  <button type="button" className="app-card-action" onClick={() => answer(item, false)}>{t("runs.deny")}</button>
                </div>
                {item.detail ? <p className="app-approval-detail">{item.detail}</p> : null}
              </RunRow>
            ))}
          </RunList>
        </section>
        <section id="runs-working">
          <h3>{t("runs.working")}</h3>
          {working.length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <RunList>
            {working.map((run) => (
              <RunRow key={run.runId}>
                <div><p>{run.title || run.goal}</p><small className={`app-run-state is-${run.status}`}>{statusLabel(run.status)}</small></div>
                <button type="button" className="app-card-action" onClick={() => { void cancelWorkRun(run.runId, apiKey).then(load).catch(fail); }}>{t("runs.cancel")}</button>
              </RunRow>
            ))}
          </RunList>
        </section>
        <section id="runs-upcoming">
          <h3>{t("runs.upcoming")}</h3>
          {upcoming.length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <RunList>
            {upcoming.map((job) => (
              <RunRow key={job.jobId}>
                <div><p>{job.prompt}</p>{job.nextRunAt ? <small className="app-muted">{when(job.nextRunAt)}</small> : null}</div>
                {job.jobId && <button type="button" className="app-card-action" onClick={() => { void deleteAgentJob(job.jobId || "", apiKey).then(load).catch(fail); }}>{t("runs.cancel")}</button>}
              </RunRow>
            ))}
          </RunList>
        </section>
        <section id="runs-finished">
          <h3>{t("runs.finished")}</h3>
          {finished.length === 0 && <p className="app-muted">{t("runs.empty")}</p>}
          <RunList>
            {finished.map((run) => (
              <RunRow key={run.runId}>
                <div><p>{run.title || run.goal}</p></div>
                <small className={`app-run-state is-${run.status}`}>{statusLabel(run.status)}</small>
              </RunRow>
            ))}
          </RunList>
        </section>
      </div>
    </div>
  );
}

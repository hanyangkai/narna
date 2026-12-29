import { type FormEvent, useEffect, useState } from "react";
import {
  acceptLoan,
  endLoan,
  gradeLoanTask,
  listEmployees,
  listLoans,
  loadLoanStatus,
  offerLoan,
  releaseLoanTask,
  sendLoanTask,
  type EmployeeRecord,
  type Loan,
  type LoanJobKind,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import { usePolling } from "../../hooks/usePolling";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

function errorKey(error: unknown): TranslationKey {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("daily job limit")) return "loan.error.limit";
  if (raw.includes("loan is not active") || raw.includes("loan not found") || raw.includes("no result is waiting")) return "loan.error.ended";
  if (raw.includes("cannot run more jobs")) return "loan.error.busy";
  return "loan.error.other";
}

/** Lend an employee to the connected workspace, or give work to one it lends. Hidden while lending is off. */
export function LoanPanel({ apiKey, connectionId }: { apiKey: string; connectionId: string }) {
  const t = useT();
  const [kinds, setKinds] = useState<LoanJobKind[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [employees, setEmployees] = useState<EmployeeRecord[]>([]);
  const [loans, setLoans] = useState<Loan[]>([]);
  const [employeeId, setEmployeeId] = useState("");
  const [chosen, setChosen] = useState<LoanJobKind[]>(["write"]);
  const [daily, setDaily] = useState(5);
  const [days, setDays] = useState(30);
  const [review, setReview] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<TranslationKey | null>(null);

  const load = () => listLoans(connectionId, apiKey).then(setLoans);

  useEffect(() => {
    loadLoanStatus(apiKey).then((status) => {
      setEnabled(status.enabled);
      setKinds(status.jobKinds);
      if (!status.enabled) return;
      void load().catch((err: unknown) => setError(errorKey(err)));
      listEmployees(apiKey).then(setEmployees).catch(() => setEmployees([]));
    }).catch(() => setEnabled(false));
  }, [apiKey, connectionId]);

  usePolling(load, 6000, enabled);

  if (!enabled) return null;

  const act = async (work: () => Promise<void>): Promise<boolean> => {
    setBusy(true);
    setError(null);
    try {
      await work();
      await load();
      return true;
    } catch (err) {
      setError(errorKey(err));
      return false;
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="app-loans">
      <h3>{t("loan.title")}</h3>
      <p className="app-muted">{t("loan.lead")}</p>
      {error && <p className="app-error-inline" role="alert">{t(error)}</p>}
      {loans.map((loan) => <LoanCard key={loan.id} loan={loan} apiKey={apiKey} busy={busy} act={act} />)}
      <form className="app-form" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void act(() => offerLoan({ connectionId, employeeId, jobKinds: chosen, dailyTasks: daily, days, reviewResults: review }, apiKey))
          .then((ok) => { if (ok) setEmployeeId(""); });
      }}>
        <label>{t("loan.employee")}
          <select value={employeeId} required onChange={(event) => setEmployeeId(event.target.value)}>
            <option value="">{t("loan.pick")}</option>
            {employees.map((row) => <option key={row.employeeId} value={row.employeeId}>{row.profile?.name || row.employeeId}</option>)}
          </select>
        </label>
        <fieldset className="app-loan-kinds">
          <legend>{t("loan.kinds")}</legend>
          {kinds.map((kind) => (
            <label key={kind}><input type="checkbox" checked={chosen.includes(kind)} onChange={() => setChosen((prev) => (prev.includes(kind) ? prev.filter((row) => row !== kind) : [...prev, kind]))} /> {t(`loan.kind.${kind}`)}</label>
          ))}
        </fieldset>
        <label>{t("loan.daily")}<input type="number" min={1} max={50} value={daily} onChange={(event) => setDaily(Number(event.target.value))} /></label>
        <label>{t("loan.days")}<input type="number" min={1} max={365} value={days} onChange={(event) => setDays(Number(event.target.value))} /></label>
        <fieldset className="app-loan-kinds">
          <label><input type="checkbox" checked={review} onChange={() => setReview(!review)} /> {t("loan.review")}</label>
        </fieldset>
        <button type="submit" className="app-card-action" disabled={busy || !employeeId || chosen.length === 0}>{t("loan.offer")}</button>
      </form>
    </div>
  );
}

function LoanCard({ loan, apiKey, busy, act }: { loan: Loan; apiKey: string; busy: boolean; act: (work: () => Promise<void>) => Promise<boolean> }) {
  const t = useT();
  const [kind, setKind] = useState<LoanJobKind>(loan.jobKinds[0]);
  const [brief, setBrief] = useState("");
  const open = loan.status === "offered" || loan.status === "active";
  return (
    <section className="app-work-card" aria-label={loan.employeeName}>
      <div className="app-work-head"><strong>{loan.employeeName}</strong><span className="app-work-status">{t(`loan.status.${loan.status}`)}</span></div>
      <p className="app-muted">{t(loan.mine ? "loan.lent" : "loan.borrowed")}: {loan.jobKinds.map((row) => t(`loan.kind.${row}`)).join(", ")}</p>
      <p className="app-muted">{t("loan.used").replace("{used}", String(loan.usedToday)).replace("{daily}", String(loan.dailyTasks)).replace("{date}", new Date(loan.expiresAt).toLocaleDateString("vi-VN"))}</p>
      {!loan.mine && loan.status === "active" ? (
        <form className="app-form" onSubmit={(event) => {
          event.preventDefault();
          if (brief.trim()) void act(() => sendLoanTask(loan.id, kind, brief, apiKey)).then((ok) => { if (ok) setBrief(""); });
        }}>
          {loan.jobKinds.length > 1 ? (
            <label>{t("loan.kinds")}
              <select value={kind} onChange={(event) => setKind(event.target.value as LoanJobKind)}>
                {loan.jobKinds.map((row) => <option key={row} value={row}>{t(`loan.kind.${row}`)}</option>)}
              </select>
            </label>
          ) : null}
          <label>{t("loan.job").replace("{name}", loan.employeeName)}<textarea rows={3} maxLength={4000} value={brief} onChange={(event) => setBrief(event.target.value)} /></label>
          <button type="submit" className="app-card-action" disabled={busy || !brief.trim()}>{t("loan.send")}</button>
        </form>
      ) : null}
      {loan.tasks.map((task) => (
        <div key={task.id} className="app-loan-task">
          <div className="app-work-head"><strong>{task.brief}</strong><span className="app-work-status">{t(`loan.task.${task.status}`)}</span></div>
          {task.result ? <div className="app-routine-preview"><AskMarkdown source={task.result} /></div> : null}
          {task.grade ? <p className="app-muted">{t(`loan.graded.${task.grade}`)}{task.gradeNote ? `. ${task.gradeNote}` : ""}</p> : null}
          {loan.mine && task.status === "review" ? (
            <div className="app-work-actions">
              <button type="button" className="is-main" disabled={busy} onClick={() => void act(() => releaseLoanTask(loan.id, task.id, true, apiKey))}>{t("loan.release")}</button>
              <button type="button" disabled={busy} onClick={() => void act(() => releaseLoanTask(loan.id, task.id, false, apiKey))}>{t("loan.keep")}</button>
            </div>
          ) : null}
          {!loan.mine && task.status === "done" && !task.grade ? (
            <div className="app-work-actions">
              <span className="app-muted">{t("loan.grade")}</span>
              <button type="button" disabled={busy} onClick={() => void act(() => gradeLoanTask(loan.id, task.id, true, "", apiKey))}>{t("loan.pass")}</button>
              <button type="button" disabled={busy} onClick={() => void act(() => gradeLoanTask(loan.id, task.id, false, "", apiKey))}>{t("loan.fail")}</button>
            </div>
          ) : null}
        </div>
      ))}
      {open ? (
        <div className="app-work-actions">
          {!loan.mine && loan.status === "offered" ? <button type="button" className="is-main" disabled={busy} onClick={() => void act(() => acceptLoan(loan.id, apiKey))}>{t("loan.accept")}</button> : null}
          <button type="button" disabled={busy} onClick={() => void act(() => endLoan(loan.id, apiKey))}>{t(loan.mine ? "loan.revoke" : "loan.return")}</button>
        </div>
      ) : null}
    </section>
  );
}

import { FormEvent, useEffect, useState } from "react";
import { createAgentJob, createMemberInvite, deleteAgentJob, fetchMembers, listAgentJobs, loanStatus } from "../../api";
import { useT } from "../../i18n";

export function SettingsExtras({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [jobs, setJobs] = useState<Array<{ jobId: string; prompt: string; nextRunAt?: string | null }>>([]);
  const [members, setMembers] = useState<Array<{ principal: string; name: string; role: string }>>([]);
  const [prompt, setPrompt] = useState("");
  const [schedule, setSchedule] = useState("");
  const [invite, setInvite] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loansOn, setLoansOn] = useState(false);
  const [inviteExpiry, setInviteExpiry] = useState("");

  const load = () => {
    listAgentJobs(apiKey).then(setJobs).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
    fetchMembers(apiKey).then((row) => setMembers(row.members || [])).catch(() => setMembers([]));
    loanStatus(apiKey).then((row) => setLoansOn(Boolean(row.enabled))).catch(() => setLoansOn(false));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  return (
    <div className="app-settings-card">
      <h3>{t("settings.schedule")}</h3>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      <form className="app-form" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void createAgentJob({ prompt, schedule: schedule || undefined }, apiKey).then(() => { setPrompt(""); setSchedule(""); setError(null); load(); }).catch((err: unknown) => {
          const raw = err instanceof Error ? err.message : t("settings.loadError");
          try {
            const parsed = JSON.parse(raw) as { detail?: string };
            setError(typeof parsed.detail === "string" ? parsed.detail : raw);
          } catch {
            setError(raw);
          }
        });
      }}>
        <label>{t("settings.schedulePrompt")}<input value={prompt} onChange={(event) => setPrompt(event.target.value)} required /></label>
        <label>{t("settings.scheduleWhen")}<input value={schedule} onChange={(event) => setSchedule(event.target.value)} /></label>
        <button type="submit" className="app-card-action">{t("settings.addSchedule")}</button>
      </form>
      <ul>{jobs.map((job) => (
        <li key={job.jobId}>
          <p>{job.prompt}{job.nextRunAt ? ` · ${new Date(job.nextRunAt).toLocaleString()}` : ""}</p>
          <button type="button" className="app-card-action" onClick={() => {
            void deleteAgentJob(job.jobId, apiKey).then(load).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
          }}>{t("settings.cancelSchedule")}</button>
        </li>
      ))}</ul>
      <h3>{t("settings.members")}</h3>
      <ul>{members.map((member) => <li key={member.principal}>{member.name} · {member.role}</li>)}</ul>
      <button type="button" className="app-card-action" onClick={() => {
        void createMemberInvite("member", apiKey).then((row) => { setInvite(row.token); setInviteExpiry(row.expiresAt || ""); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
      }}>{t("settings.invite")}</button>
      {invite && <p>{t("settings.inviteToken")}: {invite}</p>}
      {inviteExpiry && <p>{t("settings.inviteExpires")}: {inviteExpiry}</p>}
      {loansOn && <p>{t("settings.loansOn")}</p>}
    </div>
  );
}

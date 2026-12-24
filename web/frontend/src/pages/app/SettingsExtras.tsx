import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { activateOrganization, createMemberInvite, fetchMembers, fetchOrganization, joinOrganization, listOrganizations, listWorkflows, loanStatus, saveOrganization, type WorkflowRecord } from "../../api";
import { useT } from "../../i18n";

export function SettingsExtras({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [routines, setRoutines] = useState<WorkflowRecord[]>([]);
  const [members, setMembers] = useState<Array<{ principal: string; name: string; role: string }>>([]);
  const [invite, setInvite] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loansOn, setLoansOn] = useState(false);
  const [inviteExpiry, setInviteExpiry] = useState("");
  const [org, setOrg] = useState({ name: "", industry: "", about: "", timezone: "UTC", budgetUsd: null as number | null });
  const [orgReady, setOrgReady] = useState(false);
  const [joinToken, setJoinToken] = useState("");
  const [nameNote, setNameNote] = useState("");

  const load = () => {
    listWorkflows(apiKey).then((rows) => setRoutines(rows.filter((row) => row.nextRunAt && !row.paused))).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
    fetchMembers(apiKey).then((row) => setMembers(row.members || [])).catch(() => setMembers([]));
    loanStatus(apiKey).then((row) => setLoansOn(Boolean(row.enabled))).catch(() => setLoansOn(false));
    fetchOrganization(apiKey).then((row) => setOrg({
      name: row.name || "",
      industry: row.industry || "",
      about: row.about || "",
      timezone: row.timezone || "UTC",
      budgetUsd: row.budgetUsd ?? null,
    })).then(() => setOrgReady(true)).catch(() => setOrgReady(false));
  };

  useEffect(() => {
    load();
  }, [apiKey]);

  return (
    <div className="app-settings-card">
      <h3>{t("settings.orgName")}</h3>
      <label className="app-setting">
        {t("settings.orgName")}
        <input value={org.name} disabled={!orgReady} onChange={(event) => setOrg((current) => ({ ...current, name: event.target.value }))} />
      </label>
      <button type="button" className="app-card-action" disabled={!orgReady || !org.name.trim()} onClick={() => {
        void saveOrganization(org, apiKey).then(() => { setNameNote(t("settings.nameSaved")); setError(null); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
      }}>{t("settings.saveName")}</button>
      {nameNote && <p className="app-muted">{nameNote}</p>}
      <h3>{t("settings.timezone")}</h3>
      <p className="app-muted">{t("settings.timezoneLead")}</p>
      <label className="app-setting">
        {t("settings.timezone")}
        <select value={org.timezone} disabled={!orgReady} onChange={(event) => {
          const timezone = event.target.value;
          setOrg((current) => {
            const next = { ...current, timezone };
            void saveOrganization(next, apiKey).then(() => setError(null)).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
            return next;
          });
        }}>
          {Array.from(new Set([org.timezone, "Asia/Saigon", "UTC", "Asia/Bangkok", "Asia/Tokyo", "Europe/London", "America/New_York"])).map((zone) => (
            <option key={zone} value={zone}>{zone}</option>
          ))}
        </select>
      </label>
      <h3>{t("settings.schedule")}</h3>
      <p className="app-muted">{t("settings.scheduleLead")}</p>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      {routines.length === 0 && <p className="app-muted">{t("settings.scheduleEmpty")}</p>}
      <ul>{routines.map((row) => (
        <li key={row.workflowId}>
          <p>{row.name}{row.nextRunAt ? ` · ${new Date(row.nextRunAt).toLocaleString()}` : ""}</p>
        </li>
      ))}</ul>
      <p><Link to="/workflows">{t("settings.openRoutines")}</Link> · <Link to="/">{t("workflow.commandHint")}</Link></p>
      <h3>{t("settings.members")}</h3>
      <ul>{members.map((member) => <li key={member.principal}>{member.name} · {member.role === "owner" ? t("settings.roleOwner") : member.role === "member" ? t("settings.roleMember") : member.role}</li>)}</ul>
      <button type="button" className="app-card-action" onClick={() => {
        void createMemberInvite("member", apiKey).then((row) => { setInvite(row.token); setInviteExpiry(row.expiresAt || ""); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
      }}>{t("settings.invite")}</button>
      {invite && <p>{t("settings.inviteToken")}: {invite}</p>}
      {inviteExpiry && <p>{t("settings.inviteExpires")}: {inviteExpiry}</p>}
      <h3>{t("workspace.join")}</h3>
      <form className="app-form" onSubmit={(event) => {
        event.preventDefault();
        if (!joinToken.trim()) return;
        void joinOrganization(joinToken.trim(), apiKey).then(async () => {
          setError(null);
          setNameNote(t("workspace.joined"));
          const orgs = await listOrganizations(apiKey);
          const joined = orgs.organizations.find((row) => !row.home && !row.active) || orgs.organizations.find((row) => !row.home);
          if (joined) await activateOrganization(joined.orgId, apiKey);
          window.location.assign("/");
        }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("settings.loadError")));
      }}>
        <label>{t("workspace.joinToken")}<input value={joinToken} onChange={(event) => setJoinToken(event.target.value)} /></label>
        <button type="submit" className="app-card-action">{t("workspace.joinAction")}</button>
      </form>
      {loansOn && <p>{t("settings.loansOn")}</p>}
    </div>
  );
}

import { useCallback, useEffect, useState } from "react";
import { invitePerson, listPeople, removePerson, type AccessPerson, type AccessRole } from "../api";
import { useLang } from "../i18n";
import type { TranslationKey } from "../i18n/en";

const ROLES: AccessRole[] = ["view", "comment", "edit"];
export const roleName = (role: AccessRole, kind = "app") => `access.${kind === "app" ? "role" : "doc"}.${role}` as TranslationKey;

/** Invite people to one thing by a link that works once, and take the access back. Works for every kind that the server knows. */
export function AccessPeople({ kind, id, apiKey }: { kind: string; id: string; apiKey: string }) {
  const { t } = useLang();
  const [people, setPeople] = useState<AccessPerson[] | null>(null);
  const [label, setLabel] = useState("");
  const [role, setRole] = useState<AccessRole>("view");
  const [link, setLink] = useState("");
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const load = useCallback(() => { listPeople(kind, id, apiKey).then((rows) => { setPeople(rows); setFailed(false); }).catch(() => setFailed(true)); }, [kind, id, apiKey]);
  useEffect(load, [load]);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setFailed(false);
    try {
      await work();
      load();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  };
  const invite = () => run(async () => {
    setLink((await invitePerson(kind, id, { role, label }, apiKey)).link);
    setCopied(false);
    setLabel("");
  });
  return (
    <div className="share-app-rows">
      <form onSubmit={(event) => { event.preventDefault(); void invite(); }} className="share-app-rows">
        <label>{t("access.name")}<input required maxLength={80} value={label} placeholder={t("access.nameHint")} onChange={(event) => setLabel(event.target.value)} /></label>
        <label>{t("access.role")}
          <select value={role} onChange={(event) => setRole(event.target.value as AccessRole)}>{ROLES.map((row) => <option key={row} value={row}>{t(roleName(row, kind))}</option>)}</select>
        </label>
        <div className="share-app-actions"><button type="submit" className="is-main" disabled={busy}>{t("access.invite")}</button></div>
      </form>
      {link && (
        <div role="status" className="share-app-rows">
          <p>{t("access.linkHint")}</p>
          <input readOnly value={link} aria-label={t("access.link")} onFocus={(event) => event.target.select()} />
          <div className="share-app-actions"><button type="button" onClick={() => { navigator.clipboard.writeText(link).then(() => setCopied(true)).catch(() => undefined); }}>{t(copied ? "share.copied" : "share.copy")}</button></div>
        </div>
      )}
      {people && people.length > 0 && (
        <ul>
          {people.map((person) => (
            <li key={person.id}>
              <strong>{person.label || person.name}</strong> <small>{t(roleName(person.role, kind))} · {person.joined ? t("access.joined") : t(person.expired ? "access.expired" : "access.waiting")}</small>{" "}
              <button type="button" disabled={busy} onClick={() => void run(() => removePerson(kind, id, person.id, apiKey))}>{t("access.remove")}</button>
            </li>
          ))}
        </ul>
      )}
      {failed && <p role="alert">{t("access.failed")}</p>}
    </div>
  );
}

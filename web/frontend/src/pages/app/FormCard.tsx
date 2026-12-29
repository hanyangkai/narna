import { type FormEvent, useEffect, useState } from "react";
import { forgetForm, loadForms, readForm, sendForm, RateLimitError, type FormField, type SiteForm } from "../../api";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

type Values = SiteForm["values"];
type Problem = { key: TranslationKey; detail: string };

const CODES: Record<string, TranslationKey> = {
  busy: "form.errorBusy", no_browser: "form.errorBusy", no_page: "form.errorPage", no_form: "form.errorNone",
  changed: "form.errorChanged", missing: "form.errorMissing", not_sent: "form.errorNotSent", already_sent: "form.errorTwice",
};
const BLOCKED: Record<string, TranslationKey> = {
  payment: "form.blockedPayment", secret: "form.blockedSecret", robot: "form.blockedRobot", file: "form.blockedFile", unusual: "form.blockedUnusual",
};

export function formProblem(error: unknown): Problem {
  if (error instanceof RateLimitError) return { key: "form.errorLimit", detail: "" };
  try {
    const detail = JSON.parse(error instanceof Error ? error.message : "").detail;
    return { key: CODES[detail?.code] || "form.error", detail: String(detail?.message || "") };
  } catch {
    return { key: "form.error", detail: "" };
  }
}

/** Labels of required fields that are still empty. */
export const emptyFields = (fields: FormField[], values: Values) => fields.filter((row) => row.required && !values[row.id]).map((row) => row.label);

/** The site's host, shown on the button so the person knows who receives the form. */
export const siteOf = (url: string) => {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
};

/** Opens a booking or contact form on another site, fills it in, and sends it only when the person presses send. */
export function FormCard({ url, details: given = "", sessionId, apiKey, onSignIn }: { url: string; details?: string; sessionId: string; apiKey: string; onSignIn?: () => void }) {
  const t = useT();
  const [form, setForm] = useState<SiteForm | null>(null);
  const [details, setDetails] = useState(given);
  const [values, setValues] = useState<Values>({});
  const [busy, setBusy] = useState<"" | "read" | "send">("");
  const [problem, setProblem] = useState<Problem | null>(null);
  const site = siteOf(url);
  const show = (next: SiteForm) => { setForm(next); setValues(next.values); };

  useEffect(() => {
    if (!apiKey || !sessionId) return;
    let stale = false;
    loadForms(sessionId, apiKey).then((rows) => {
      const saved = rows.find((row) => row.url === url);
      if (!stale && saved) { setForm((prev) => prev || saved); setValues((prev) => (Object.keys(prev).length ? prev : saved.values)); }
    }).catch(() => undefined);
    return () => { stale = true; };
  }, [apiKey, sessionId, url]);

  const act = async (step: "read" | "send", work: () => Promise<SiteForm>) => {
    setBusy(step);
    setProblem(null);
    try {
      show(await work());
    } catch (err) {
      setProblem(formProblem(err));
    } finally {
      setBusy("");
    }
  };

  if (!apiKey) return <div className="app-work-actions"><button type="button" onClick={onSignIn}>{t("form.signIn")}</button></div>;

  const alert = problem && <p className="app-error-inline" role="alert">{t(problem.key)}{problem.detail && ` ${problem.detail}`}</p>;
  const open = (label: TranslationKey) => <a href={form?.pageUrl || url} target="_blank" rel="noreferrer">{t(label)}</a>;
  const again = (
    <button type="button" disabled={!!busy} onClick={() => {
      if (form) void forgetForm(form.id, apiKey).catch(() => undefined);
      setForm(null);
      setProblem(null);
    }}>{t("form.again")}</button>
  );

  if (!form) {
    return (
      <form className="app-work-card app-quote app-site-form" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        void act("read", () => readForm({ url, details, sessionId }, apiKey));
      }}>
        <div className="app-work-head"><strong>{t("form.title").replace("{site}", site)}</strong></div>
        <p className="app-muted">{t("form.lead")}</p>
        <label className="app-quote-field">{t("form.details")}
          <textarea rows={3} maxLength={2000} placeholder={t("form.detailsHint")} value={details} onChange={(event) => setDetails(event.target.value)} />
        </label>
        {alert}
        <div className="app-work-actions">
          <button type="submit" className="is-main" disabled={!!busy || !details.trim()}>{t(busy ? "form.reading" : "form.read")}</button>
          {problem && open("form.open")}
        </div>
      </form>
    );
  }

  if (form.status !== "draft") {
    return (
      <section className="app-work-card app-quote app-site-form" aria-label={t("form.title").replace("{site}", site)}>
        <div className="app-work-head">
          <strong>{t("form.title").replace("{site}", site)}</strong>
          <span className={`app-work-status is-${form.status === "sent" ? "done" : "sending"}`}>{t(form.status === "sent" ? "form.sent" : "form.unsure")}</span>
        </div>
        <p className="app-muted">{t(form.status === "sent" ? "form.sentNote" : "form.unsureNote")}</p>
        {form.reply && <><strong>{t("form.reply")}</strong><p className="app-quote-text is-reply">{form.reply}</p></>}
        {form.shot && <details><summary>{t("form.shot")}</summary><img src={`data:image/jpeg;base64,${form.shot}`} alt={t("form.shot")} /></details>}
        <details><summary>{t("form.values")}</summary>
          <dl>{form.fields.filter((row) => form.values[row.id]).map((row) => (
            <div key={row.id}><dt>{row.label}</dt><dd>{form.values[row.id] === true ? "✓" : form.values[row.id]}</dd></div>
          ))}</dl>
        </details>
        <div className="app-work-actions">{open("form.open")}{again}</div>
      </section>
    );
  }

  const empty = emptyFields(form.fields, values);
  const byHand = form.blocked === "payment" || form.blocked === "secret";
  return (
    <form className="app-work-card app-quote app-site-form" onSubmit={(event: FormEvent) => {
      event.preventDefault();
      if (!form.blocked) void act("send", () => sendForm(form.id, values, apiKey));
    }}>
      <div className="app-work-head"><strong>{form.title || t("form.title").replace("{site}", site)}</strong></div>
      <p className="app-muted">{t(BLOCKED[form.blocked] || "form.check").replace("{site}", siteOf(form.pageUrl || url))}</p>
      {!byHand && form.fields.map((row) => (
        <Field key={row.id} row={row} value={values[row.id]} onChange={(value) => setValues((prev) => ({ ...prev, [row.id]: value }))} />
      ))}
      {alert}
      {!form.blocked && empty.length > 0 && <p className="app-muted">{t("form.empty")} {empty.join(", ")}</p>}
      <div className="app-work-actions">
        {!form.blocked && <button type="submit" className="is-main" disabled={!!busy || empty.length > 0}>{busy === "send" ? t("form.sending") : t("form.send").replace("{site}", siteOf(form.pageUrl || url))}</button>}
        {open(form.blocked ? "form.openSelf" : "form.open")}
        {again}
      </div>
    </form>
  );
}

function Field({ row, value, onChange }: { row: FormField; value: string | true | undefined; onChange: (value: string | true) => void }) {
  const t = useT();
  const text = typeof value === "string" ? value : "";
  if (row.type === "file" || row.type === "multiple" || row.type === "password") return <p className="app-muted">{row.label}: {t("form.skipped")}</p>;
  const label = `${row.label.replace(/\s*\*\s*$/, "")}${row.required ? " *" : ""}`;
  if (row.type === "checkbox") {
    return <label className="app-quote-pick"><input type="checkbox" checked={value === true} onChange={(event) => onChange(event.target.checked || "")} /><span>{label}</span></label>;
  }
  return (
    <label className="app-quote-field">{label}
      {row.type === "select" || row.type === "radio" ? (
        <select value={text} onChange={(event) => onChange(event.target.value)}>
          <option value="">{t("form.choose")}</option>
          {row.options.map((option, index) => <option key={index} value={option}>{option}</option>)}
        </select>
      ) : row.type === "textarea" ? (
        <textarea rows={3} maxLength={row.max || 2000} value={text} onChange={(event) => onChange(event.target.value)} />
      ) : (
        <input type={["date", "time", "datetime-local", "month", "email", "tel", "number"].includes(row.type) ? row.type : "text"} step={row.type === "number" ? "any" : undefined}
          maxLength={row.max || undefined} value={text} onChange={(event) => onChange(event.target.value)} />
      )}
    </label>
  );
}

/** Providers in an answer whose page has a contact or booking form. */
export function ProviderForms({ providers, ...rest }: { providers: Array<{ name: string; url: string; form?: boolean }>; sessionId: string; apiKey: string; onSignIn?: () => void }) {
  const t = useT();
  const [chosen, setChosen] = useState("");
  const rows = providers.filter((row) => row.form && row.url);
  if (!rows.length || !rest.apiKey) return null;
  return (
    <>
      <div className="app-work-actions">
        {rows.map((row) => <button key={row.url} type="button" aria-pressed={chosen === row.url} onClick={() => setChosen(chosen === row.url ? "" : row.url)}>{t("form.fillFor").replace("{name}", row.name)}</button>)}
      </div>
      {chosen && <FormCard key={chosen} url={chosen} {...rest} />}
    </>
  );
}

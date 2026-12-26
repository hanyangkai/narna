import { type FormEvent, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { changeQuoteItem, checkQuoteReplies, loadQuotes, sendQuoteItem, startQuote, type Quote, type QuoteItem, type QuoteOptions } from "../../api";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

export function quoteErrorKey(error: unknown): TranslationKey {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("connect gmail")) return "quote.errorGmail";
  if (raw.includes("too many quote")) return "quote.errorLimit";
  return "quote.error";
}

/** Zalo cannot be opened with a text, so the text is copied first. */
export const zaloLink = (phone: string) => `https://zalo.me/${phone}`;
export const smsLink = (phone: string, message: string) => `sms:${phone}?&body=${encodeURIComponent(message)}`;
export const mailLink = (item: Pick<QuoteItem, "email" | "message">, subject: string) =>
  `mailto:${item.email}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(item.message)}`;

const money = (value: number) => `${value.toLocaleString("vi-VN")}đ`;

/** Under an answer that names providers: ask them for a quote, one approved message at a time, and compare the answers. */
export function QuoteCard({ options, sessionId, apiKey, onSignIn }: { options: QuoteOptions; sessionId: string; apiKey: string; onSignIn?: () => void }) {
  const t = useT();
  const [quote, setQuote] = useState<Quote | null>(null);
  const [gmail, setGmail] = useState(false);
  const [details, setDetails] = useState("");
  const [chosen, setChosen] = useState<string[]>(options.providers.map((row) => row.url || row.name));
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<TranslationKey | null>(null);
  const [error, setError] = useState<TranslationKey | null>(null);

  useEffect(() => {
    if (!apiKey || !sessionId) return;
    let stale = false;
    loadQuotes(sessionId, apiKey).then((data) => {
      if (stale) return;
      setGmail(data.gmail);
      setQuote((prev) => prev || data.quotes.find((row) => row.service === options.service && row.area === options.area) || null);
    }).catch(() => undefined);
    return () => { stale = true; };
  }, [apiKey, sessionId, options.service, options.area]);

  const act = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
    } catch (err) {
      setError(quoteErrorKey(err));
      // The server may have changed the message's state before it failed.
      await loadQuotes(sessionId, apiKey).then((data) => {
        setGmail(data.gmail);
        setQuote((prev) => data.quotes.find((row) => row.id === prev?.id) || prev);
      }).catch(() => undefined);
    } finally {
      setBusy(false);
    }
  };
  const put = (item: QuoteItem) => setQuote((prev) => prev && { ...prev, items: prev.items.map((row) => (row.id === item.id ? item : row)) });

  if (!apiKey) {
    return <div className="app-work-actions"><button type="button" onClick={onSignIn}>{t("quote.signIn")}</button></div>;
  }

  if (!quote) {
    return (
      <form className="app-work-card app-quote" onSubmit={(event: FormEvent) => {
        event.preventDefault();
        const providers = options.providers.filter((row) => chosen.includes(row.url || row.name));
        void act(async () => setQuote(await startQuote({ service: options.service, area: options.area, providers, sessionId, details }, apiKey)));
      }}>
        <div className="app-work-head"><strong>{t("quote.title")}</strong></div>
        <p className="app-muted">{t("quote.lead")}</p>
        {options.providers.map((row) => {
          const key = row.url || row.name;
          return (
            <label key={key} className="app-quote-pick">
              <input type="checkbox" checked={chosen.includes(key)} onChange={() => setChosen((prev) => (prev.includes(key) ? prev.filter((one) => one !== key) : [...prev, key]))} />
              <span>{row.name}</span><em>{row.phone || row.email}</em>
            </label>
          );
        })}
        <label className="app-quote-field">{t("quote.details")}
          <textarea rows={2} maxLength={600} placeholder={t("quote.detailsHint")} value={details} onChange={(event) => setDetails(event.target.value)} />
        </label>
        {error && <p className="app-error-inline" role="alert">{t(error)}</p>}
        <div className="app-work-actions"><button type="submit" className="is-main" disabled={busy || !chosen.length}>{t("quote.write")}</button></div>
      </form>
    );
  }

  const answered = quote.items.filter((item) => item.reply);
  return (
    <section className="app-work-card app-quote" aria-label={t("quote.title")}>
      <div className="app-work-head"><strong>{t("quote.title")}</strong></div>
      <p className="app-muted">{t("quote.lead")}</p>
      {quote.items.map((item) => (
        <QuoteRow key={item.id} item={item} gmail={gmail} busy={busy} subject={quote.service}
          onSend={(message) => act(async () => put(await sendQuoteItem(item.id, item.email, message, apiKey)))}
          onChange={(body) => act(async () => put(await changeQuoteItem(item.id, body, apiKey)))} />
      ))}
      {quote.items.some((item) => item.sentBy === "gmail" && !item.reply) && (
        <div className="app-work-actions">
          <button type="button" disabled={busy} onClick={() => void act(async () => {
            const data = await checkQuoteReplies(quote.id, apiKey);
            setQuote(data.quote);
            if (!data.found) setNote("quote.noReplies");
          })}>{t("quote.check")}</button>
        </div>
      )}
      {note && <p className="app-muted" role="status">{t(note)}</p>}
      {error && <p className="app-error-inline" role="alert">{t(error)}</p>}
      {answered.length > 0 && (
        <div className="app-quote-compare">
          <strong>{t("quote.compare")}</strong>
          <table>
            <thead><tr><th>{t("quote.provider")}</th><th>{t("quote.quoted")}</th><th>{t("quote.listed")}</th></tr></thead>
            <tbody>
              {answered.map((item) => (
                <tr key={item.id}><td>{item.name}</td><td>{item.replyPrices.map(money).join(", ") || t("quote.noPrice")}</td><td>{item.price || "-"}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="app-muted">{t("quote.compareNote")}</p>
        </div>
      )}
    </section>
  );
}

function QuoteRow({ item, gmail, busy, subject, onSend, onChange }: {
  item: QuoteItem; gmail: boolean; busy: boolean; subject: string;
  onSend: (message: string) => Promise<void>;
  onChange: (body: Parameters<typeof changeQuoteItem>[1]) => Promise<void>;
}) {
  const t = useT();
  const [message, setMessage] = useState(item.message);
  const [reply, setReply] = useState("");
  const [way, setWay] = useState<"zalo" | "sms" | "call" | "email">(item.phone ? "call" : "email");
  const [copied, setCopied] = useState<TranslationKey | null>(null);
  const draft = item.status === "draft";
  const save = () => { if (message.trim() && message !== item.message) void onChange({ message }); };

  return (
    <div className="app-quote-row">
      <div className="app-work-head">
        <strong>{item.name}</strong>
        <span className={`app-work-status is-${item.status === "sent" ? "done" : item.status}`}>{t(`quote.${item.status}`)}</span>
      </div>
      <p className="app-muted">{[item.phone, item.email].filter(Boolean).join(" · ")}</p>
      {draft ? (
        <>
          <textarea rows={4} maxLength={2000} aria-label={t("quote.message").replace("{name}", item.name)} value={message} onChange={(event) => setMessage(event.target.value)} onBlur={save} />
          <div className="app-work-actions">
            {item.email && gmail && <button type="button" className="is-main" disabled={busy || !message.trim()} onClick={() => void onSend(message)}>{t("quote.gmail").replace("{email}", item.email)}</button>}
            {item.zalo && (
              <a href={zaloLink(item.phone)} target="_blank" rel="noreferrer" onClick={() => {
                setWay("zalo");
                // Not awaited: waiting would make the browser block the new tab.
                navigator.clipboard.writeText(message).then(() => setCopied("quote.copied"), () => setCopied("quote.copyFailed"));
              }}>{t("quote.zalo")}</a>
            )}
            {item.zalo && <a className="is-phone-only" href={smsLink(item.phone, message)} onClick={() => setWay("sms")}>{t("quote.sms")}</a>}
            {item.phone && <a className="is-phone-only" href={`tel:${item.phone}`} onClick={() => setWay("call")}>{t("quote.call")}</a>}
            {item.email && !gmail && <a href={mailLink({ email: item.email, message }, subject)} onClick={() => setWay("email")}>{t("quote.mail")}</a>}
            <button type="button" disabled={busy} onClick={() => void onChange(message.trim() ? { message, sentBy: way } : { sentBy: way })}>{t("quote.markSent")}</button>
          </div>
          {copied && <p className="app-muted" role="status">{t(copied)}</p>}
          {item.email && !gmail && <p className="app-muted"><Link to="/connections">{t("quote.connect")}</Link></p>}
        </>
      ) : <p className="app-quote-text">{item.message}</p>}
      {item.status === "sending" && (
        <>
          <p className="app-error-inline" role="alert">{t("quote.unsure")}</p>
          <div className="app-work-actions">
            <button type="button" disabled={busy} onClick={() => void onChange({ sentBy: "email" })}>{t("quote.markSent")}</button>
            <button type="button" disabled={busy} onClick={() => void onChange({ notSent: true })}>{t("quote.notSent")}</button>
          </div>
        </>
      )}
      {item.reply ? <p className="app-quote-text is-reply">{item.reply}</p> : item.status === "sent" && (
        <>
          <textarea rows={2} maxLength={4000} aria-label={t("quote.reply").replace("{name}", item.name)} placeholder={t("quote.replyHint")} value={reply} onChange={(event) => setReply(event.target.value)} />
          <div className="app-work-actions"><button type="button" disabled={busy || !reply.trim()} onClick={() => void onChange({ reply })}>{t("quote.saveReply")}</button></div>
        </>
      )}
    </div>
  );
}

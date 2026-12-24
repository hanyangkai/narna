import { FormEvent, useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  acceptNetworkInvite,
  coordinateNetwork,
  createNetworkInvite,
  decideNetworkMessage,
  endNetworkConnection,
  listNetwork,
  listNetworkMessages,
  loadNetworkAvailability,
  proposeNetworkMessage,
  replyNetwork,
  saveNetworkAvailability,
  saveNetworkRule,
  type NetworkConnection,
  type NetworkMessage,
} from "../../api";
import { useT } from "../../i18n";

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

export function NetworkPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [params] = useSearchParams();
  const [connections, setConnections] = useState<NetworkConnection[]>([]);
  const [invite, setInvite] = useState("");
  const [token, setToken] = useState(params.get("invite") || "");
  const [openId, setOpenId] = useState("");
  const [messages, setMessages] = useState<NetworkMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [rule, setRule] = useState("");
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [availability, setAvailability] = useState("");
  const [plan, setPlan] = useState("");
  const [savedNote, setSavedNote] = useState("");
  const statusLabel = (status: string) => {
    if (status === "delivered") return t("network.statusDelivered");
    if (status === "held") return t("network.statusHeld");
    if (status === "dropped") return t("network.statusDropped");
    return status;
  };

  const load = () => {
    listNetwork(apiKey).then((data) => {
      setConnections(data.connections || []);
    }).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
  };

  const loadMessages = (connectionId: string) => {
    listNetworkMessages(connectionId, apiKey).then(setMessages).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
  };

  useEffect(() => {
    load();
    loadNetworkAvailability(apiKey).then(setAvailability).catch(() => undefined);
  }, [apiKey]);

  useEffect(() => {
    const incoming = params.get("invite") || "";
    if (incoming) setToken(incoming);
  }, [params]);

  useEffect(() => {
    if (!openId) return;
    const timer = window.setInterval(() => loadMessages(openId), 5000);
    return () => window.clearInterval(timer);
  }, [openId, apiKey]);

  const open = (connection: NetworkConnection) => {
    setOpenId(connection.connectionId);
    setRule(connection.rule);
    loadMessages(connection.connectionId);
  };

  const inviteLink = invite ? `${window.location.origin}/network?invite=${encodeURIComponent(invite)}` : "";

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide">
        <h2>{t("network.title")}</h2>
        <p className="app-muted">{t("network.lead")}</p>
        <p className="app-muted">{t("network.storageNote")}</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <div className="app-form">
          <button type="button" className="app-card-action" onClick={() => {
            setError(null);
            createNetworkInvite(apiKey).then((row) => { setInvite(row.token); setCopied(false); }).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
          }}>{t("network.createInvite")}</button>
          {invite && (
            <>
              <p>{t("network.inviteOnce")}: <code>{invite}</code></p>
              <p>{t("network.inviteLink")}: <code>{inviteLink}</code></p>
              <button type="button" className="app-card-action" onClick={() => {
                void navigator.clipboard.writeText(inviteLink).then(() => setCopied(true)).catch(() => setError(t("network.copyFailed")));
              }}>{copied ? t("network.copied") : t("network.copyLink")}</button>
            </>
          )}
          <form onSubmit={(event: FormEvent) => {
            event.preventDefault();
            if (!token.trim()) return;
            acceptNetworkInvite(token.trim(), apiKey).then(() => { setToken(""); load(); }).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
          }}>
            <label>{t("network.accept")}<input value={token} onChange={(event) => setToken(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("network.join")}</button>
          </form>
        </div>
        {connections.length === 0 && <p className="app-muted">{t("network.empty")}</p>}
        <ul>
          {connections.map((connection) => (
            <li key={connection.connectionId}>
              <button type="button" className="app-card-action" onClick={() => open(connection)}>{connection.peerLabel}</button>
              <button type="button" className="app-card-action" onClick={() => { void endNetworkConnection(connection.connectionId, apiKey).then(() => { if (openId === connection.connectionId) setOpenId(""); load(); }).catch((err: unknown) => setError(fail(err, t("network.loadError")))); }}>{t("network.end")}</button>
            </li>
          ))}
        </ul>
        {openId && (
          <section>
            <h3>{t("network.rule")}</h3>
            <p className="app-muted">{t("network.ruleHint")}</p>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              saveNetworkRule(openId, rule, apiKey).then(load).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
            }}>
              <label>{t("network.rule")}<textarea value={rule} onChange={(event) => setRule(event.target.value)} rows={4} /></label>
              <button type="submit" className="app-card-action">{t("network.saveRule")}</button>
            </form>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              saveNetworkAvailability(availability, apiKey).then(() => setSavedNote(t("network.availabilitySaved"))).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
            }}>
              <label>{t("network.availability")}<input value={availability} onChange={(event) => setAvailability(event.target.value)} /></label>
              <button type="submit" className="app-card-action">{t("network.saveAvailability")}</button>
              {savedNote && <p className="app-muted">{savedNote}</p>}
            </form>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              if (!plan.trim()) return;
              coordinateNetwork(openId, plan, apiKey).then(() => { setPlan(""); loadMessages(openId); }).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
            }}>
              <label>{t("network.coordinate")}<input value={plan} onChange={(event) => setPlan(event.target.value)} /></label>
              <button type="submit" className="app-card-action">{t("network.coordinateAction")}</button>
            </form>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              if (!draft.trim()) return;
              proposeNetworkMessage(openId, draft, apiKey).then(() => {
                setDraft("");
                loadMessages(openId);
              }).catch((err: unknown) => setError(fail(err, t("network.loadError"))));
            }}>
              <label>{t("network.message")}<input value={draft} onChange={(event) => setDraft(event.target.value)} /></label>
              <button type="submit" className="app-card-action">{t("network.send")}</button>
            </form>
            {messages.length === 0 && <p className="app-muted">{t("network.noMessages")}</p>}
            <ul>
              {messages.map((message) => (
                <li key={message.messageId}>
                  <p className="app-muted">{message.mine ? t("network.you") : t("network.peer")}</p>
                  <p>{message.text}</p>
                  <p className="app-muted">{statusLabel(message.status)}{message.reason ? ` · ${message.reason}` : ""}</p>
                  {message.status === "delivered" && message.mine === false && !message.repliedBy && (
                    <button type="button" className="app-card-action" onClick={() => { void replyNetwork(openId, message.messageId, apiKey).then(() => loadMessages(openId)).catch((err: unknown) => setError(fail(err, t("network.loadError")))); }}>{t("network.reply")}</button>
                  )}
                  {message.status === "held" && message.mine !== false && (
                    <>
                      <button type="button" className="app-card-action" onClick={() => { void decideNetworkMessage(message.messageId, true, apiKey).then(() => loadMessages(openId)).catch((err: unknown) => setError(fail(err, t("network.loadError")))); }}>{t("runs.approve")}</button>
                      <button type="button" className="app-card-action" onClick={() => { void decideNetworkMessage(message.messageId, false, apiKey).then(() => loadMessages(openId)).catch((err: unknown) => setError(fail(err, t("network.loadError")))); }}>{t("network.drop")}</button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </div>
  );
}

import { FormEvent, useEffect, useState } from "react";
import {
  acceptNetworkInvite,
  createNetworkInvite,
  decideNetworkMessage,
  endNetworkConnection,
  listNetwork,
  listNetworkMessages,
  proposeNetworkMessage,
  saveNetworkRule,
  type NetworkConnection,
  type NetworkMessage,
} from "../../api";
import { useT } from "../../i18n";

export function NetworkPane({ apiKey }: { apiKey: string }) {
  const t = useT();
  const [connections, setConnections] = useState<NetworkConnection[]>([]);
  const [note, setNote] = useState("");
  const [invite, setInvite] = useState("");
  const [token, setToken] = useState("");
  const [openId, setOpenId] = useState("");
  const [messages, setMessages] = useState<NetworkMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [rule, setRule] = useState("");
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    listNetwork(apiKey).then((data) => {
      setConnections(data.connections || []);
      setNote(data.note || "");
    }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
  };

  useEffect(() => { load(); }, [apiKey]);

  const open = (connection: NetworkConnection) => {
    setOpenId(connection.connectionId);
    setRule(connection.rule);
    listNetworkMessages(connection.connectionId, apiKey).then(setMessages).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
  };

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide">
        <h2>{t("network.title")}</h2>
        <p className="app-muted">{t("network.lead")}</p>
        <p className="app-muted">{note}</p>
        {error && <p className="app-error-inline" role="alert">{error}</p>}
        <div className="app-form">
          <button type="button" className="app-card-action" onClick={() => {
            createNetworkInvite(apiKey).then((row) => setInvite(row.token)).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
          }}>{t("network.createInvite")}</button>
          {invite && <p>{t("network.inviteOnce")}: <code>{invite}</code></p>}
          <form onSubmit={(event: FormEvent) => {
            event.preventDefault();
            acceptNetworkInvite(token, apiKey).then(() => { setToken(""); load(); }).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
          }}>
            <label>{t("network.accept")}<input value={token} onChange={(event) => setToken(event.target.value)} /></label>
            <button type="submit" className="app-card-action">{t("network.join")}</button>
          </form>
        </div>
        <ul>
          {connections.map((connection) => (
            <li key={connection.connectionId}>
              <button type="button" className="app-card-action" onClick={() => open(connection)}>{connection.peerLabel}</button>
              <button type="button" className="app-card-action" onClick={() => { void endNetworkConnection(connection.connectionId, apiKey).then(load); }}>{t("network.end")}</button>
            </li>
          ))}
        </ul>
        {openId && (
          <section>
            <h3>{t("network.rule")}</h3>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              saveNetworkRule(openId, rule, apiKey).then(load).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
            }}>
              <label>{t("network.rule")}<input value={rule} onChange={(event) => setRule(event.target.value)} /></label>
              <button type="submit" className="app-card-action">{t("network.saveRule")}</button>
            </form>
            <form className="app-form" onSubmit={(event) => {
              event.preventDefault();
              proposeNetworkMessage(openId, draft, apiKey).then(() => {
                setDraft("");
                return listNetworkMessages(openId, apiKey);
              }).then(setMessages).catch((err: unknown) => setError(err instanceof Error ? err.message : t("network.loadError")));
            }}>
              <label>{t("network.message")}<input value={draft} onChange={(event) => setDraft(event.target.value)} /></label>
              <button type="submit" className="app-card-action">{t("network.send")}</button>
            </form>
            <ul>
              {messages.map((message) => (
                <li key={message.messageId}>
                  <p>{message.text}</p>
                  <p className="app-muted">{message.status}{message.reason ? ` · ${message.reason}` : ""}</p>
                  {message.status === "held" && (
                    <>
                      <button type="button" className="app-card-action" onClick={() => { void decideNetworkMessage(message.messageId, true, apiKey).then(() => listNetworkMessages(openId, apiKey)).then(setMessages); }}>{t("runs.approve")}</button>
                      <button type="button" className="app-card-action" onClick={() => { void decideNetworkMessage(message.messageId, false, apiKey).then(() => listNetworkMessages(openId, apiKey)).then(setMessages); }}>{t("network.drop")}</button>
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

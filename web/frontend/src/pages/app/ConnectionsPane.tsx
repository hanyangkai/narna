import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  authorizeConnector,
  disconnectConnector,
  fetchConnectActivity,
  fetchConnectCatalog,
  testConnector,
  type ConnectCatalog,
  type ConnectConnector,
} from "../../api";

const STATUS_LABEL: Record<string, string> = {
  connected: "Connected",
  disconnected: "Not connected",
  needs_operator_credentials: "Waiting for Google OAuth setup",
  not_available: "Not available yet",
  error: "Connection error",
};

function connectError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  try {
    const parsed = JSON.parse(raw) as { detail?: { detail?: string; missing?: string[]; redirectUri?: string } | string };
    const detail = parsed.detail;
    if (detail && typeof detail === "object") {
      const missing = detail.missing?.length ? ` Missing: ${detail.missing.join(", ")}.` : "";
      const redirect = detail.redirectUri ? ` Register redirect URI ${detail.redirectUri}.` : "";
      return `${detail.detail || "Connection was not started."}${missing}${redirect}`;
    }
    if (typeof detail === "string") return detail;
  } catch {
    /* plain text */
  }
  return raw || "Connection was not started.";
}

export function ConnectionsPane({ apiKey }: { apiKey: string }) {
  const [params] = useSearchParams();
  const [catalog, setCatalog] = useState<ConnectCatalog | null>(null);
  const [activity, setActivity] = useState<Array<{ at: string; event: string; connectorId?: string; action?: string; accountLabel?: string }>>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");

  async function reload() {
    const [next, events] = await Promise.all([fetchConnectCatalog(apiKey), fetchConnectActivity(apiKey)]);
    setCatalog(next);
    setActivity(events.slice().reverse());
  }

  useEffect(() => {
    void reload().catch((err: unknown) => setError(connectError(err)));
  }, [apiKey]);

  useEffect(() => {
    const oauth = params.get("oauth");
    if (oauth === "ok") setNote(`Connected ${params.get("connector") || "account"}.`);
    if (oauth === "error") setError("Google did not finish the connection. The account is still disconnected.");
  }, [params]);

  const categories = useMemo(() => {
    const values = new Set((catalog?.connectors || []).map((row) => row.category));
    return ["all", ...Array.from(values)];
  }, [catalog]);

  const rows = (catalog?.connectors || []).filter((row) => {
    const hay = `${row.name} ${row.description}`.toLowerCase();
    return (category === "all" || row.category === category) && hay.includes(query.trim().toLowerCase());
  });

  async function connect(row: ConnectConnector, access: "read" | "read_write") {
    setBusy(row.id);
    setError("");
    setNote("");
    try {
      const started = await authorizeConnector(apiKey, row.id, access);
      if (!started.authorizeUrl) throw new Error("Google did not return an authorization URL.");
      window.location.assign(started.authorizeUrl);
    } catch (err) {
      setError(connectError(err));
      setBusy("");
    }
  }

  async function run(row: ConnectConnector, kind: "test" | "disconnect") {
    setBusy(`${kind}:${row.id}`);
    setError("");
    setNote("");
    try {
      if (kind === "test") {
        const result = await testConnector(apiKey, row.id);
        if (!result.ok) throw new Error(result.error || "Connection test failed.");
        setNote(`${row.name} responded for ${result.account?.accountLabel || "the connected account"}.`);
      } else {
        const result = await disconnectConnector(apiKey, row.id);
        setNote(
          result.providerRevoked
            ? `${row.name} was disconnected and Google access was revoked.`
            : `${row.name} was removed from this workspace.${result.revokeError ? ` ${result.revokeError}` : ""}`
        );
      }
      await reload();
    } catch (err) {
      setError(connectError(err));
    } finally {
      setBusy("");
    }
  }

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-connect">
        <p className="app-muted">
          Connect an account once. Chat, agents, and AI Companies can use only the permissions that account granted.
          Sending mail or creating a calendar event still needs approval.
        </p>
        {params.get("oauth") || note ? <p className="app-connect-note">{note}</p> : null}
        {error ? <p className="app-connect-error" role="alert">{error}</p> : null}
        {!catalog ? <p className="app-muted">Loading connections…</p> : null}
        {catalog && !catalog.oauthConfigured ? (
          <p className="app-connect-note">
            Gmail, Drive, and Calendar stay disconnected until the operator sets NARNA_GOOGLE_CLIENT_ID and NARNA_GOOGLE_CLIENT_SECRET.
            NARNA will not mark an account connected without a verified Google token.
          </p>
        ) : null}
        <div className="app-connect-filters">
          <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search connectors" aria-label="Search connectors" />
          <select value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Connector category">
            {categories.map((item) => (
              <option key={item} value={item}>{item === "all" ? "All categories" : item}</option>
            ))}
          </select>
        </div>
        <ul className="app-cards">
          {rows.map((row) => (
            <li key={row.id} className="app-card">
              <strong>{row.name}</strong>
              <p className="app-muted">{row.description}</p>
              <p className="app-connect-status">{STATUS_LABEL[row.status] || row.status}</p>
              {row.account ? (
                <p>
                  {row.account.accountLabel || "Connected account"}
                  {row.account.lastUsedAt ? ` · last used ${row.account.lastUsedAt}` : ""}
                </p>
              ) : null}
              {row.account?.scopes?.length ? <p className="app-muted">Granted: {row.account.scopes.join(", ")}</p> : null}
              {row.actions.length ? (
                <p className="app-muted">{row.actions.map((action) => action.summary).join(" · ")}</p>
              ) : null}
              <div className="app-card-actions">
                {row.implemented && row.status !== "connected" ? (
                  <>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connect(row, "read")}>
                      Connect read access
                    </button>
                    {row.permissions.includes("write") ? (
                      <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connect(row, "read_write")}>
                        Connect read and write
                      </button>
                    ) : null}
                  </>
                ) : null}
                {row.account ? (
                  <>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "test")}>Test connection</button>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "disconnect")}>Disconnect</button>
                    {row.implemented ? (
                      <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connect(row, row.account?.access === "read_write" ? "read_write" : "read")}>
                        Reconnect
                      </button>
                    ) : null}
                  </>
                ) : null}
              </div>
            </li>
          ))}
        </ul>
        <h2>Recent activity</h2>
        {activity.length === 0 ? <p className="app-muted">No connection activity yet.</p> : (
          <ul className="app-connect-activity">
            {activity.slice(0, 20).map((event, index) => (
              <li key={`${event.at}-${index}`}>
                <span>{event.at}</span>
                <span>{event.event}{event.connectorId ? ` · ${event.connectorId}` : ""}{event.action ? ` · ${event.action}` : ""}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="app-muted">
          Shop channels such as Facebook stay in the <Link to="/shop?tab=channels">shop workspace</Link>.
        </p>
      </div>
    </div>
  );
}

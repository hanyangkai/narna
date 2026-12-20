import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  authorizeConnector,
  connectMcpServer,
  connectWithCredentials,
  disconnectConnector,
  disconnectMcpServer,
  fetchConnectActivity,
  fetchConnectCatalog,
  fetchConnectGrants,
  rotateConnectWebhook,
  saveConnectGrants,
  testConnector,
  testMcpServer,
  type ConnectCatalog,
  type ConnectConnector,
} from "../../api";

const STATUS_LABEL: Record<string, string> = {
  connected: "Connected",
  disconnected: "Not connected",
  needs_operator_credentials: "Waiting for operator credentials",
  not_available: "Not available yet",
  managed_in_shop: "Managed in Social business",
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

export function ConnectionsPane({ apiKey, skills = [] }: { apiKey: string; skills?: Array<{ skillId: string; name: string }> }) {
  const [params] = useSearchParams();
  const [catalog, setCatalog] = useState<ConnectCatalog | null>(null);
  const [activity, setActivity] = useState<Array<{ at: string; event: string; connectorId?: string; action?: string; accountLabel?: string }>>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [busy, setBusy] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [mcpName, setMcpName] = useState("");
  const [mcpUrl, setMcpUrl] = useState("");
  const [mcpToken, setMcpToken] = useState("");
  const [hookSecret, setHookSecret] = useState("");
  const [grants, setGrants] = useState<Record<string, string[]>>({});
  const [grantAgent, setGrantAgent] = useState("");
  const [grantLimit, setGrantLimit] = useState(false);
  const [grantPicks, setGrantPicks] = useState<string[]>([]);

  async function reload() {
    const [next, events, grantRows] = await Promise.all([
      fetchConnectCatalog(apiKey),
      fetchConnectActivity(apiKey),
      fetchConnectGrants(apiKey),
    ]);
    setCatalog(next);
    setActivity(events.slice().reverse());
    setGrants(grantRows.agents || {});
  }

  useEffect(() => {
    void reload().catch((err: unknown) => setError(connectError(err)));
  }, [apiKey]);

  useEffect(() => {
    const oauth = params.get("oauth");
    if (oauth === "ok") setNote(`Connected ${params.get("connector") || "account"}.`);
    if (oauth === "error") setError("The provider did not finish the connection. The account is still disconnected.");
  }, [params]);

  const categories = useMemo(() => {
    const values = new Set((catalog?.connectors || []).map((row) => row.category));
    return ["all", ...Array.from(values)];
  }, [catalog]);

  const rows = (catalog?.connectors || []).filter((row) => {
    const hay = `${row.name} ${row.description}`.toLowerCase();
    return (category === "all" || row.category === category) && hay.includes(query.trim().toLowerCase());
  });

  async function connectCredentials(row: ConnectConnector) {
    setBusy(row.id);
    setError("");
    setNote("");
    try {
      const body: Record<string, string> = {};
      for (const field of row.credentialFields || []) body[field.id] = fields[`${row.id}.${field.id}`] || "";
      const result = await connectWithCredentials(apiKey, row.id, body);
      if (!result.ok) throw new Error("The provider did not verify this credential.");
      setNote(`${row.name} connected as ${result.account?.accountLabel || "the verified account"}.`);
      await reload();
    } catch (err) {
      setError(connectError(err));
    } finally {
      setBusy("");
    }
  }

  async function connect(row: ConnectConnector, access: "read" | "read_write") {
    setBusy(row.id);
    setError("");
    setNote("");
    try {
      const started = await authorizeConnector(apiKey, row.id, access);
      if (!started.authorizeUrl) throw new Error("The provider did not return an authorization URL.");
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
            ? `${row.name} was disconnected and provider access was revoked.`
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
          Sending mail, posting a message, or changing an external record still needs approval.
        </p>
        {params.get("oauth") || note ? <p className="app-connect-note">{note}</p> : null}
        {error ? <p className="app-connect-error" role="alert">{error}</p> : null}
        {!catalog ? <p className="app-muted">Loading connections…</p> : null}
        <p className="app-connect-note">
          An account is marked connected only after the provider verifies it. Missing operator credentials leave the connector disconnected.
        </p>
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
              {row.missing?.length ? <p className="app-muted">Missing: {row.missing.join(", ")}</p> : null}
              {row.account?.scopes?.length ? <p className="app-muted">Granted: {row.account.scopes.join(", ")}</p> : null}
              {row.actions.length ? (
                <p className="app-muted">{row.actions.map((action) => action.summary).join(" · ")}</p>
              ) : null}
              {row.authType === "api_key" ? (
                <div className="app-connect-fields">
                  {(row.credentialFields || []).map((field) => (
                    <input
                      key={field.id}
                      type={field.secret ? "password" : "text"}
                      placeholder={field.label}
                      aria-label={`${row.name} ${field.label}`}
                      value={fields[`${row.id}.${field.id}`] || ""}
                      onChange={(event) => setFields((prev) => ({ ...prev, [`${row.id}.${field.id}`]: event.target.value }))}
                    />
                  ))}
                </div>
              ) : null}
              <div className="app-card-actions">
                {row.authType === "oauth2" && row.status !== "connected" ? (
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
                {row.authType === "api_key" ? (
                  <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connectCredentials(row)}>
                    {row.status === "connected" ? "Verify and replace" : "Verify and connect"}
                  </button>
                ) : null}
                {row.authType === "shop" ? <Link to="/app/social-business?tab=channels">Open social channels</Link> : null}
                {row.account && row.authType !== "shop" ? (
                  <>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "test")}>Test connection</button>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "disconnect")}>Disconnect</button>
                    {row.authType === "oauth2" ? (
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
        <h2>MCP servers</h2>
        <p className="app-muted">A server is stored only after it answers initialize and tools/list. Tools that are not marked read-only need approval.</p>
        <div className="app-connect-fields">
          <input value={mcpName} onChange={(event) => setMcpName(event.target.value)} placeholder="Server name" aria-label="MCP server name" />
          <input value={mcpUrl} onChange={(event) => setMcpUrl(event.target.value)} placeholder="https://mcp.example.com" aria-label="MCP server URL" />
          <input value={mcpToken} onChange={(event) => setMcpToken(event.target.value)} placeholder="Optional bearer token" aria-label="MCP bearer token" type="password" />
          <button
            type="button"
            className="app-card-action"
            disabled={Boolean(busy)}
            onClick={() => {
              setBusy("mcp");
              setError("");
              void connectMcpServer(apiKey, { name: mcpName, url: mcpUrl, token: mcpToken })
                .then(async (result) => {
                  setNote(`${result.server.name} connected with ${result.server.tools.length} tools.`);
                  setMcpToken("");
                  await reload();
                })
                .catch((err: unknown) => setError(connectError(err)))
                .finally(() => setBusy(""));
            }}
          >
            Verify and add MCP server
          </button>
        </div>
        <ul className="app-cards">
          {(catalog?.mcpServers || []).map((server) => (
            <li key={server.id} className="app-card">
              <strong>{server.name}</strong>
              <p className="app-muted">{server.url}</p>
              <p className="app-connect-status">{server.status === "connected" ? "Connected" : server.status}</p>
              <p className="app-muted">{server.tools.map((tool) => tool.name).join(" · ") || "No tools returned"}</p>
              <div className="app-card-actions">
                <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => {
                  setBusy(server.id);
                  void testMcpServer(apiKey, server.id).then(async (result) => {
                    if (!result.ok) throw new Error(result.error || "MCP test failed");
                    setNote(`${server.name} answered tools/list.`);
                    await reload();
                  }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                }}>Test connection</button>
                <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => {
                  setBusy(server.id);
                  void disconnectMcpServer(apiKey, server.id).then(async () => {
                    setNote(`${server.name} was removed.`);
                    await reload();
                  }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                }}>Disconnect</button>
              </div>
            </li>
          ))}
        </ul>
        <h2>Webhook inbox</h2>
        <p className="app-muted">
          Providers can post to this workspace only with the hook secret. Creating a secret does not subscribe a provider by itself.
        </p>
        {catalog?.webhook?.path ? <p>Hook path: {catalog.webhook.path}</p> : <p className="app-muted">No hook secret yet.</p>}
        {hookSecret ? <p className="app-connect-note">Copy this secret now. It is not shown again. {hookSecret}</p> : null}
        <button
          type="button"
          className="app-card-action"
          disabled={Boolean(busy)}
          onClick={() => {
            setBusy("hook");
            void rotateConnectWebhook(apiKey).then(async (result) => {
              setHookSecret(result.secret || "");
              setNote("Webhook secret created. Register the hook path and secret with the provider.");
              await reload();
            }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
          }}
        >
          {catalog?.webhook?.secretSet ? "Rotate webhook secret" : "Create webhook secret"}
        </button>
        <h2>Agent grants</h2>
        <p className="app-muted">An agent with no saved grant can use every connected app. Saving a grant limits that agent to the selected apps.</p>
        {skills.length === 0 ? <p className="app-muted">No agents are installed in this workspace.</p> : (
          <div className="app-connect-fields">
            <select value={grantAgent} onChange={(event) => {
              const next = event.target.value;
              setGrantAgent(next);
              const saved = grants[next];
              setGrantLimit(Array.isArray(saved));
              setGrantPicks(saved || []);
            }} aria-label="Agent grant">
              <option value="">Choose an agent</option>
              {skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
            </select>
            {grantAgent ? (
              <>
                <label>
                  <input type="checkbox" checked={grantLimit} onChange={(event) => setGrantLimit(event.target.checked)} />
                  Limit this agent to selected apps
                </label>
                {grantLimit ? [...(catalog?.connectors || []).map((row) => ({ id: row.id, name: row.name })), { id: "mcp", name: "MCP servers" }].map((row) => (
                  <label key={row.id}>
                    <input
                      type="checkbox"
                      checked={grantPicks.includes(row.id)}
                      onChange={(event) => setGrantPicks((prev) => event.target.checked ? [...prev, row.id] : prev.filter((id) => id !== row.id))}
                    />
                    {row.name}
                  </label>
                )) : null}
                <button
                  type="button"
                  className="app-card-action"
                  disabled={Boolean(busy)}
                  onClick={() => {
                    const next = { ...grants };
                    if (grantLimit) next[grantAgent] = grantPicks;
                    else delete next[grantAgent];
                    setBusy("grant");
                    void saveConnectGrants(apiKey, next).then((saved) => {
                      setGrants(saved.agents || {});
                      setNote("Agent grant saved.");
                    }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                  }}
                >
                  Save agent grant
                </button>
              </>
            ) : null}
          </div>
        )}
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
          Social channels such as Facebook stay in <Link to="/app/social-business?tab=channels">Social business</Link>. Connect a channel there to activate it.
        </p>
      </div>
    </div>
  );
}

import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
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
  saveConnectOauthApp,
  testConnector,
  testMcpServer,
  type ConnectCatalog,
  type ConnectConnector,
} from "../../api";
import { ProviderLogo } from "./ProviderLogo";
import { useT } from "../../i18n";

const STATUS_LABEL: Record<string, string> = {
  connected: "Connected",
  disconnected: "Not connected",
  needs_operator_credentials: "Requires setup",
  not_available: "Not available yet",
  managed_in_shop: "Managed in Social business",
  error: "Reauthorization required",
};

const CATEGORY_LABEL: Record<string, string> = {
  google: "Google",
  microsoft: "Microsoft",
  social: "Social",
  commerce: "Commerce",
  business: "CRM and sales",
  productivity: "Work apps",
  analytics: "Analytics and payments",
  shipping: "Shipping",
};

const TABS = [
  ["discover", "Discover"],
  ["mine", "My Connections"],
  ["categories", "Categories"],
  ["activity", "Activity"],
  ["permissions", "Permissions"],
  ["setup", "Setup"],
] as const;

type Tab = (typeof TABS)[number][0];

function connectError(err: unknown): string {
  const raw = err instanceof Error ? err.message : String(err);
  try {
    const parsed = JSON.parse(raw) as { detail?: { detail?: string; missing?: string[]; redirectUri?: string } | string };
    const detail = parsed.detail;
    if (detail && typeof detail === "object") {
      const missing = detail.missing?.length ? ` Missing: ${detail.missing.join(", ")}.` : "";
      const redirect = detail.redirectUri ? ` Callback URI: ${detail.redirectUri}.` : "";
      return `${detail.detail || "Connection was not started."}${missing}${redirect}`;
    }
    if (typeof detail === "string") return detail;
  } catch {
    /* plain text */
  }
  return raw || "Connection was not started.";
}

function shopHref(row: ConnectConnector): string {
  return row.managedIn === "shipping" ? "/social-business?tab=shipping" : "/social-business?tab=channels";
}

function availability(row: ConnectConnector): string {
  if (row.status === "connected") return "Connected";
  if (!row.implemented) return "Not available";
  if (row.authType === "shop") return row.status === "error" ? "Needs attention" : "Managed in Social business";
  if (row.status === "needs_operator_credentials") return "Requires setup";
  if (row.status === "error") return "Needs attention";
  return "Available";
}

export function ConnectionsPane({ apiKey, skills = [] }: { apiKey: string; skills?: Array<{ skillId: string; name: string }> }) {
  const t = useT();
  const [params] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const [catalog, setCatalog] = useState<ConnectCatalog | null>(null);
  const [activity, setActivity] = useState<Array<{ at: string; event: string; connectorId?: string; action?: string; accountLabel?: string }>>([]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [capability, setCapability] = useState("all");
  const [popularOnly, setPopularOnly] = useState(false);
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
  const [wizard, setWizard] = useState<{ id: string; step: number; access: "read" | "read_write" } | null>(null);
  const [confirmDisconnect, setConfirmDisconnect] = useState("");
  const [oauthProvider, setOauthProvider] = useState("google");
  const [oauthClientId, setOauthClientId] = useState("");
  const [oauthClientSecret, setOauthClientSecret] = useState("");

  const parts = location.pathname.replace(/^\/app/, "").split("/").filter(Boolean);
  const setupRoute = parts[0] === "admin" || parts[1] === "setup";
  const detailId = !setupRoute && parts[0] === "connections" && parts[1] && parts[1] !== "setup" ? parts[1] : "";
  const tabParam = params.get("tab");
  const tab: Tab = setupRoute ? "setup" : TABS.some(([id]) => id === tabParam) ? (tabParam as Tab) : "discover";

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
    const hay = `${row.name} ${row.description} ${row.id} ${row.category}`.toLowerCase();
    const statusOk =
      statusFilter === "all" ||
      row.status === statusFilter ||
      (statusFilter === "available" && row.implemented && row.authType !== "shop" && row.status === "disconnected");
    const capabilityOk =
      capability === "all" ||
      (capability === "read" && row.actions.some((action) => action.access === "read")) ||
      (capability === "write" && row.actions.some((action) => action.access === "write")) ||
      (capability === "shop" && row.authType === "shop");
    return (
      (category === "all" || row.category === category) &&
      hay.includes(query.trim().toLowerCase()) &&
      statusOk &&
      capabilityOk &&
      (!popularOnly || Boolean(row.popular))
    );
  });

  const connected = (catalog?.connectors || []).filter((row) => row.status === "connected" || row.status === "error");
  const detail = (catalog?.connectors || []).find((row) => row.id === detailId) || null;
  const wizardRow = wizard ? (catalog?.connectors || []).find((row) => row.id === wizard.id) || null : null;

  function openTab(next: Tab) {
    navigate(next === "setup" ? "/connections/setup" : next === "discover" ? "/connections" : `/connections?tab=${next}`);
  }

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
      setWizard(null);
      await reload();
    } catch (err) {
      setError(connectError(err));
      document.querySelector(".app-panel")?.scrollTo(0, 0);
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
      document.querySelector(".app-panel")?.scrollTo(0, 0);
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
        setConfirmDisconnect("");
      }
      await reload();
    } catch (err) {
      setError(connectError(err));
      document.querySelector(".app-panel")?.scrollTo(0, 0);
    } finally {
      setBusy("");
    }
  }

  function cardActions(row: ConnectConnector, compact: boolean) {
    return (
      <div className="app-card-actions app-connect-actions">
        {detailId !== row.id ? <Link className="app-card-action" to={`/connections/${row.id}`}>View details</Link> : null}
        {row.authType === "shop" ? <Link className="app-card-action" to={shopHref(row)}>Open in Social business</Link> : null}
        {row.implemented && row.authType === "oauth2" && row.status !== "connected" ? (
          <button type="button" className="app-card-action" disabled={Boolean(busy) || row.status === "needs_operator_credentials"} onClick={() => setWizard({ id: row.id, step: 1, access: "read" })}>
            Connect
          </button>
        ) : null}
        {row.implemented && row.authType === "api_key" && compact ? (
          <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => setWizard({ id: row.id, step: 1, access: "read" })}>
            {row.status === "connected" ? "Replace credential" : t("connections.connect")}
          </button>
        ) : null}
        {row.account && row.authType !== "shop" && row.implemented ? (
          <>
            <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "test")}>{t("connections.test")}</button>
            {confirmDisconnect === row.id ? (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "disconnect")}>Confirm disconnect</button>
            ) : (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => setConfirmDisconnect(row.id)}>{t("connections.disconnect")}</button>
            )}
            {row.authType === "oauth2" ? (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connect(row, row.account?.access === "read_write" ? "read_write" : "read")}>
                Reauthorize
              </button>
            ) : null}
          </>
        ) : null}
      </div>
    );
  }

  function renderCard(row: ConnectConnector, compact = true) {
    return (
      <li key={row.id} className="app-connect-card">
        <div className="app-connect-card-head">
          <ProviderLogo id={row.id} name={row.name} />
          <div>
            <strong>{row.name}</strong>
            <p className="app-muted">{CATEGORY_LABEL[row.category] || row.category}</p>
          </div>
          <span className={`app-connect-pill app-connect-pill-${row.status}`}>{availability(row)}</span>
        </div>
        <p className="app-muted">{row.description}</p>
        <p className="app-connect-status">{STATUS_LABEL[row.status] || row.status}</p>
        {row.account ? <p>{row.account.accountLabels?.join(", ") || row.account.accountLabel || "Connected account"}</p> : null}
        {row.actions.length ? <p className="app-connect-caps">{row.actions.map((action) => action.summary).join(" · ")}</p> : <p className="app-connect-caps">No executable actions are registered.</p>}
        {row.missing?.length ? <p className="app-muted">Server setup is missing: {row.missing.join(", ")}. A workspace user cannot finish this connection until those values are on the server.</p> : null}
        {row.setupNote && !row.implemented ? <p className="app-muted">{row.setupNote}</p> : null}
        {!compact && row.authType === "api_key" && row.implemented ? (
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
            <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connectCredentials(row)}>
              Verify and connect
            </button>
          </div>
        ) : null}
        {cardActions(row, compact)}
      </li>
    );
  }

  return (
    <div className="app-panel">
      <div className="app-panel-inner app-panel-wide app-connect">
        <div className="app-connect-head">
          <div>
            <p className="app-muted">
              Connect an external account once. Chat, agents, and AI Companies can use only what that account granted.
              A row is marked connected only after the provider or Social business has verified it.
            </p>
          </div>
          <p className="app-connect-count">{catalog ? `${catalog.connectors.length} applications` : "Loading"}</p>
        </div>
        <nav className="app-connect-tabs" aria-label="Connection sections">
          {TABS.map(([id, label]) => (
            <button key={id} type="button" className={tab === id && !detailId ? "is-active" : ""} onClick={() => openTab(id)}>
              {label}
            </button>
          ))}
        </nav>
        {params.get("oauth") || note ? <p className="app-connect-note">{note}</p> : null}
        {error ? <p className="app-connect-error" role="alert">{error}</p> : null}
        {!catalog ? <p className="app-muted">{t("connections.loading")}</p> : null}

        {detailId && catalog && !detail ? <p className="app-connect-error">That application is not in the catalog.</p> : null}
        {detail ? (
          <section className="app-connect-detail">
            <Link to="/connections">Back to Discover</Link>
            <div className="app-connect-card-head">
              <ProviderLogo id={detail.id} name={detail.name} />
              <div>
                <h2>{detail.name}</h2>
                <p className="app-muted">{CATEGORY_LABEL[detail.category] || detail.category}</p>
              </div>
              <span className={`app-connect-pill app-connect-pill-${detail.status}`}>{availability(detail)}</span>
            </div>
            <p>{detail.description}</p>
            <p className="app-connect-status">{STATUS_LABEL[detail.status] || detail.status}</p>
            {detail.account ? (
              <dl className="app-connect-facts">
                <div><dt>Account</dt><dd>{detail.account.accountLabels?.join(", ") || detail.account.accountLabel}</dd></div>
                <div><dt>Access</dt><dd>{detail.account.access || "Not recorded"}</dd></div>
                <div><dt>Granted scopes</dt><dd>{detail.account.scopes?.length ? detail.account.scopes.join(", ") : "No scopes recorded"}</dd></div>
                <div><dt>Last test</dt><dd>{detail.account.lastTestAt || "Not tested yet"}</dd></div>
                <div><dt>Last activity</dt><dd>{detail.account.lastUsedAt || "No activity yet"}</dd></div>
                <div><dt>Token expiry</dt><dd>{detail.account.expiresAt || "Not reported"}</dd></div>
                {detail.account.lastError ? <div><dt>Last error</dt><dd>{detail.account.lastError}</dd></div> : null}
              </dl>
            ) : (
              <p className="app-muted">No connected account is stored for this application.</p>
            )}
            <h3>Available actions</h3>
            {detail.actions.length ? (
              <ul className="app-connect-activity">
                {detail.actions.map((action) => (
                  <li key={action.id}><span>{action.summary}</span><span className="app-muted">{action.tool} · {action.access}</span></li>
                ))}
              </ul>
            ) : <p className="app-muted">This application has no executable tool.</p>}
            <h3>MCP tools</h3>
            <p className="app-muted">
              {detail.actions.length
                ? "These tools are registered only because an execution handler exists. An agent still needs the account connected, and write actions still need approval."
                : "No MCP tool is registered for this application."}
            </p>
            {detail.missing?.length ? <p className="app-muted">Missing operator setup: {detail.missing.join(", ")}. Callback URL: {catalog?.callbackUrl || "shown after setup"}.</p> : null}
            {detail.setupNote ? <p className="app-muted">{detail.setupNote}</p> : null}
            <h3>Recent activity</h3>
            {activity.filter((event) => event.connectorId === detail.id).length === 0 ? <p className="app-muted">No activity for this application yet.</p> : (
              <ul className="app-connect-activity">
                {activity.filter((event) => event.connectorId === detail.id).slice(0, 12).map((event, index) => (
                  <li key={`${event.at}-${index}`}><span>{event.at}</span><span>{event.event}{event.action ? ` · ${event.action}` : ""}</span></li>
                ))}
              </ul>
            )}
            {detail.authType === "api_key" && detail.implemented ? (
              <div className="app-connect-fields">
                {(detail.credentialFields || []).map((field) => (
                  <input
                    key={field.id}
                    type={field.secret ? "password" : "text"}
                    placeholder={field.label}
                    aria-label={`${detail.name} ${field.label}`}
                    value={fields[`${detail.id}.${field.id}`] || ""}
                    onChange={(event) => setFields((prev) => ({ ...prev, [`${detail.id}.${field.id}`]: event.target.value }))}
                  />
                ))}
                <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connectCredentials(detail)}>Verify and connect</button>
              </div>
            ) : null}
            {cardActions(detail, false)}
          </section>
        ) : null}

        {!detailId && tab === "discover" ? (
          <>
            <div className="app-connect-filters">
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search applications" aria-label="Search applications" />
              <select value={category} onChange={(event) => setCategory(event.target.value)} aria-label="Application category">
                {categories.map((item) => <option key={item} value={item}>{item === "all" ? "All categories" : CATEGORY_LABEL[item] || item}</option>)}
              </select>
              <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label="Connection status">
                <option value="all">All statuses</option>
                <option value="connected">Connected</option>
                <option value="disconnected">Not connected</option>
                <option value="available">Available to connect</option>
                <option value="needs_operator_credentials">Requires setup</option>
                <option value="managed_in_shop">Managed in Social business</option>
                <option value="not_available">Not available yet</option>
                <option value="error">Needs attention</option>
              </select>
              <select value={capability} onChange={(event) => setCapability(event.target.value)} aria-label="Capability">
                <option value="all">All capabilities</option>
                <option value="read">Can read</option>
                <option value="write">Has an approved write action</option>
                <option value="shop">Managed in Social business</option>
              </select>
              <label className="app-connect-check">
                <input type="checkbox" checked={popularOnly} onChange={(event) => setPopularOnly(event.target.checked)} />
                Popular
              </label>
            </div>
            <p className="app-muted">{rows.length} shown. Unavailable applications stay listed so the catalog is complete, and they cannot be connected.</p>
            <ul className="app-connect-grid">{rows.map((row) => renderCard(row))}</ul>
          </>
        ) : null}

        {!detailId && tab === "mine" ? (
          connected.length === 0 ? <p className="app-muted">No external account is connected in this workspace.</p> : (
            <ul className="app-connect-grid">{connected.map((row) => renderCard(row, false))}</ul>
          )
        ) : null}

        {!detailId && tab === "categories" ? (
          <div className="app-connect-categories">
            {categories.filter((item) => item !== "all").map((item) => (
              <section key={item}>
                <h3>{CATEGORY_LABEL[item] || item}</h3>
                <ul className="app-connect-grid">
                  {(catalog?.connectors || []).filter((row) => row.category === item).map((row) => renderCard(row))}
                </ul>
              </section>
            ))}
          </div>
        ) : null}

        {!detailId && tab === "activity" ? (
          activity.length === 0 ? <p className="app-muted">No connection activity yet.</p> : (
            <ul className="app-connect-activity">
              {activity.slice(0, 40).map((event, index) => (
                <li key={`${event.at}-${index}`}>
                  <span>{event.at}</span>
                  <span>{event.event}{event.connectorId ? ` · ${event.connectorId}` : ""}{event.action ? ` · ${event.action}` : ""}</span>
                </li>
              ))}
            </ul>
          )
        ) : null}

        {!detailId && tab === "permissions" ? (
          <>
            <h3>Granted scopes</h3>
            {connected.length === 0 ? <p className="app-muted">No connected account has granted scopes yet.</p> : (
              <ul className="app-connect-activity">
                {connected.map((row) => (
                  <li key={row.id}>
                    <span>{row.name}</span>
                    <span>{row.account?.scopes?.length ? row.account.scopes.join(", ") : row.authType === "shop" ? "Managed in Social business" : "No scopes recorded"}</span>
                  </li>
                ))}
              </ul>
            )}
            <h3>Agent grants</h3>
            <p className="app-muted">An agent with no saved grant can use every connected app. Saving a grant limits that agent to the selected apps. Write actions still need approval.</p>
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
                    {grantLimit ? [...(catalog?.connectors || []).filter((row) => row.implemented).map((row) => ({ id: row.id, name: row.name })), { id: "mcp", name: "MCP servers" }].map((row) => (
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
          </>
        ) : null}

        {!detailId && tab === "setup" ? (
          <section>
            <h3>Operator setup</h3>
            <p className="app-muted">{t("connections.oauthLead")}</p>
            <p>Callback URL: {catalog?.callbackUrl || "Sign in to load the callback URL."}</p>
            <p>Google callback URL: {catalog?.googleCallbackUrl || catalog?.callbackUrl || "Sign in to load the Google callback URL."}</p>
            <form className="app-connect-fields" onSubmit={(event) => {
              event.preventDefault();
              setBusy("oauth-app");
              setError("");
              saveConnectOauthApp(apiKey, { provider: oauthProvider, clientId: oauthClientId, clientSecret: oauthClientSecret })
                .then(() => { setOauthClientSecret(""); setNote(t("connections.oauthApp")); return reload(); })
                .catch((err: unknown) => setError(connectError(err)))
                .finally(() => setBusy(""));
            }}>
              <select value={oauthProvider} onChange={(event) => setOauthProvider(event.target.value)} aria-label="OAuth provider">
                {["google", "microsoft", "slack", "notion"].map((provider) => <option key={provider} value={provider}>{provider}</option>)}
              </select>
              <input value={oauthClientId} onChange={(event) => setOauthClientId(event.target.value)} placeholder={t("connections.clientId")} aria-label={t("connections.clientId")} />
              <input type="password" value={oauthClientSecret} onChange={(event) => setOauthClientSecret(event.target.value)} placeholder={t("connections.clientSecret")} aria-label={t("connections.clientSecret")} />
              <button type="submit" className="app-card-action" disabled={Boolean(busy)}>{t("connections.oauthApp")}</button>
            </form>
            {catalog?.oauthApps?.length ? <p className="app-muted">{catalog.oauthApps.join(", ")}</p> : null}
            <ul className="app-connect-activity">
              {(catalog?.connectors || []).filter((row) => row.implemented && row.authType === "oauth2").map((row) => (
                <li key={row.id}>
                  <span>{row.name}</span>
                  <span>{row.missing?.length ? `Missing ${row.missing.join(", ")}` : row.status === "needs_operator_credentials" ? "Requires setup" : "Operator credentials are present or not required"}</span>
                </li>
              ))}
            </ul>
            <h3>MCP servers</h3>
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
            <ul className="app-connect-grid">
              {(catalog?.mcpServers || []).map((server) => (
                <li key={server.id} className="app-connect-card">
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
            <h3>Webhook inbox</h3>
            <p className="app-muted">Providers can post to this workspace only with the hook secret. Creating a secret does not subscribe a provider by itself.</p>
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
          </section>
        ) : null}

        {wizard && wizardRow ? (
          <div className="app-connect-wizard" role="dialog" aria-modal="true" aria-labelledby="connect-wizard-title">
            <div className="app-connect-wizard-card">
              <p className="app-muted">Step {wizard.step} of 4</p>
              <h3 id="connect-wizard-title">Connect {wizardRow.name}</h3>
              {wizard.step === 1 ? <p>{wizardRow.description}</p> : null}
              {wizard.step === 2 ? (
                <p>
                  NARNA can use the actions listed for this application after the provider verifies the account.
                  {wizardRow.actions.length ? ` ${wizardRow.actions.map((action) => action.summary).join(" · ")}.` : " No actions are registered."}
                  {" "}Sending, posting, or changing an external record still needs approval.
                </p>
              ) : null}
              {wizard.step === 3 ? (
                wizardRow.status === "needs_operator_credentials" ? (
                  <p>This application requires operator setup before authorization can start. Missing: {(wizardRow.missing || []).join(", ") || "provider credentials"}. The account will stay disconnected.</p>
                ) : wizardRow.authType === "api_key" ? (
                  <div className="app-connect-fields">
                    {(wizardRow.credentialFields || []).map((field) => (
                      <input
                        key={field.id}
                        type={field.secret ? "password" : "text"}
                        placeholder={field.label}
                        aria-label={`${wizardRow.name} ${field.label}`}
                        value={fields[`${wizardRow.id}.${field.id}`] || ""}
                        onChange={(event) => setFields((prev) => ({ ...prev, [`${wizardRow.id}.${field.id}`]: event.target.value }))}
                      />
                    ))}
                  </div>
                ) : (
                  <label>
                    Access
                    <select value={wizard.access} onChange={(event) => setWizard({ ...wizard, access: event.target.value === "read_write" ? "read_write" : "read" })}>
                      <option value="read">Read</option>
                      {wizardRow.permissions.includes("write") ? <option value="read_write">Read and write</option> : null}
                    </select>
                  </label>
                )
              ) : null}
              {wizard.step === 4 ? (
                <p>
                  {wizardRow.status === "needs_operator_credentials"
                    ? `Authorization cannot start until operator setup is complete. Missing: ${(wizardRow.missing || []).join(", ") || "provider credentials"}. The account stays disconnected.`
                    : wizardRow.authType === "oauth2"
                    ? "NARNA will open the provider authorization page. The account is stored only after the provider returns and the connection is validated."
                    : "NARNA will call the provider with the credential you entered. A failed check stores nothing."}
                </p>
              ) : null}
              <div className="app-card-actions">
                <button type="button" className="app-card-action" onClick={() => setWizard(null)}>Cancel</button>
                {wizard.step > 1 ? <button type="button" className="app-card-action" onClick={() => setWizard({ ...wizard, step: wizard.step - 1 })}>Back</button> : null}
                {wizard.step < 4 ? <button type="button" className="app-card-action" onClick={() => setWizard({ ...wizard, step: wizard.step + 1 })}>Continue</button> : null}
                {wizard.step === 4 && wizardRow.status !== "needs_operator_credentials" ? (
                  <button
                    type="button"
                    className="app-card-action"
                    disabled={Boolean(busy)}
                    onClick={() => {
                      if (wizardRow.authType === "api_key") void connectCredentials(wizardRow);
                      else void connect(wizardRow, wizard.access);
                    }}
                  >
                    {wizardRow.authType === "oauth2" ? "Open provider authorization" : "Verify and connect"}
                  </button>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}
      </div>
    </div>
  );
}

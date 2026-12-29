import { useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  authorizeConnector,
  acceptMcpTools,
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
  setMcpAutoRun,
  testMcpServer,
  type ConnectCatalog,
  type ConnectConnector,
} from "../../api";
import { ProviderLogo } from "./ProviderLogo";
import { useLang, type TranslationKey } from "../../i18n";
import { agentName } from "../../lib/agentText";
import { actionSummary, connectorDescription } from "../../lib/connectorText";

const CATEGORY_LABEL: Record<string, TranslationKey> = {
  google: "conn.cat.google",
  microsoft: "conn.cat.microsoft",
  social: "conn.cat.social",
  commerce: "conn.cat.commerce",
  business: "conn.cat.business",
  productivity: "conn.cat.productivity",
  analytics: "conn.cat.analytics",
  shipping: "conn.cat.shipping",
};

const TABS = [
  ["discover", "conn.tab.discover"],
  ["mine", "conn.tab.mine"],
  ["categories", "conn.tab.categories"],
  ["activity", "conn.tab.activity"],
  ["permissions", "conn.tab.permissions"],
  ["setup", "conn.tab.setup"],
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

function availability(row: ConnectConnector): TranslationKey {
  if (row.status === "connected") return "conn.connected";
  if (!row.implemented) return "conn.notAvailable";
  if (row.authType === "shop") return row.status === "error" ? "conn.attention" : "conn.inSales";
  if (row.status === "needs_operator_credentials") return "conn.notOpen";
  if (row.status === "error") return "conn.attention";
  return "conn.available";
}

export function ConnectionsPane({ apiKey, skills = [] }: { apiKey: string; skills?: Array<{ skillId: string; name: string }> }) {
  const { lang, t } = useLang();
  const categoryName = (id: string) => (CATEGORY_LABEL[id] ? t(CATEGORY_LABEL[id]) : id);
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
    if (oauth === "ok") setNote(t("conn.connectedNote").replace("{name}", params.get("connector") || t("conn.account")));
    if (oauth === "error") setError(t("conn.oauthFailed"));
  }, [params]);

  const categories = useMemo(() => {
    const values = new Set((catalog?.connectors || []).map((row) => row.category));
    return ["all", ...Array.from(values)];
  }, [catalog]);

  const rows = (catalog?.connectors || []).filter((row) => {
    const hay = `${row.name} ${row.description} ${connectorDescription(row, lang)} ${row.id} ${row.category}`.toLowerCase();
    // Apps that do not work yet show up only when someone looks for them.
    const hidden = availability(row) === "conn.notAvailable";
    const statusOk =
      (statusFilter === "all" && (!hidden || Boolean(query.trim()))) ||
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
      if (!result.ok) throw new Error(t("conn.badCredential"));
      setNote(t("conn.connectedAs").replace("{name}", row.name).replace("{account}", result.account?.accountLabel || t("conn.account")));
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
      if (!started.authorizeUrl) throw new Error(t("conn.noUrl"));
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
        if (!result.ok) throw new Error(result.error || t("conn.testFailed"));
        setNote(t("conn.testOk").replace("{name}", row.name).replace("{account}", result.account?.accountLabel || t("conn.account")));
      } else {
        const result = await disconnectConnector(apiKey, row.id);
        setNote(
          result.providerRevoked
            ? t("conn.revoked").replace("{name}", row.name)
            : `${t("conn.removed").replace("{name}", row.name)}${result.revokeError ? ` ${result.revokeError}` : ""}`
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

  async function changeMcp(serverId: string, change: () => Promise<unknown>) {
    setBusy(serverId);
    setError("");
    try {
      await change();
      await reload();
    } catch (err: unknown) {
      setError(connectError(err));
    } finally {
      setBusy("");
    }
  }

  function cardActions(row: ConnectConnector, compact: boolean) {
    return (
      <div className="app-card-actions app-connect-actions">
        {detailId !== row.id ? <Link className="app-card-action" to={`/connections/${row.id}`}>{t("conn.details")}</Link> : null}
        {row.authType === "shop" ? <Link className="app-card-action" to={shopHref(row)}>{t("conn.openSales")}</Link> : null}
        {row.implemented && row.authType === "oauth2" && row.status !== "connected" ? (
          <button type="button" className="app-card-action" disabled={Boolean(busy) || row.status === "needs_operator_credentials"} onClick={() => setWizard({ id: row.id, step: 1, access: "read" })}>
            {t("connections.connect")}
          </button>
        ) : null}
        {row.implemented && row.authType === "api_key" && compact ? (
          <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => setWizard({ id: row.id, step: 1, access: "read" })}>
            {row.status === "connected" ? t("conn.replace") : t("connections.connect")}
          </button>
        ) : null}
        {row.account && row.authType !== "shop" && row.implemented ? (
          <>
            <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "test")}>{t("connections.test")}</button>
            {confirmDisconnect === row.id ? (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void run(row, "disconnect")}>{t("conn.confirmDisconnect")}</button>
            ) : (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => setConfirmDisconnect(row.id)}>{t("connections.disconnect")}</button>
            )}
            {row.authType === "oauth2" ? (
              <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connect(row, row.account?.access === "read_write" ? "read_write" : "read")}>
                {t("conn.reauthorize")}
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
            <p className="app-muted">{categoryName(row.category)}</p>
          </div>
          <span className={`app-connect-pill app-connect-pill-${row.status}`}>{t(availability(row))}</span>
        </div>
        <p className="app-muted">{connectorDescription(row, lang)}</p>
        {row.account ? <p>{row.account.accountLabels?.join(", ") || row.account.accountLabel || t("conn.connectedAccount")}</p> : null}
        {row.actions.length ? <p className="app-connect-caps">{row.actions.map((action) => actionSummary(action.summary, lang)).join(" · ")}</p> : <p className="app-connect-caps">{t("conn.noActions")}</p>}
        {row.missing?.length ? <p className="app-muted">{t("conn.notOpenLead")}</p> : null}
        {row.setupNote && !row.implemented && lang !== "vi" ? <p className="app-muted">{row.setupNote}</p> : null}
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
              {t("conn.verify")}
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
              {t("conn.lead")}
            </p>
          </div>
          <p className="app-connect-count">{catalog ? t("conn.count").replace("{n}", String(catalog.connectors.length)) : t("company.loadingShort")}</p>
        </div>
        <nav className="app-connect-tabs" aria-label={t("conn.sections")}>
          {TABS.map(([id, label]) => (
            <button key={id} type="button" className={tab === id && !detailId ? "is-active" : ""} onClick={() => openTab(id)}>
              {t(label)}
            </button>
          ))}
        </nav>
        {params.get("oauth") || note ? <p className="app-connect-note">{note}</p> : null}
        {error ? <p className="app-connect-error" role="alert">{error}</p> : null}
        {!catalog ? <p className="app-muted">{t("connections.loading")}</p> : null}

        {detailId && catalog && !detail ? <p className="app-connect-error">{t("conn.notInCatalog")}</p> : null}
        {detail ? (
          <section className="app-connect-detail">
            <Link to="/connections">{t("conn.back")}</Link>
            <div className="app-connect-card-head">
              <ProviderLogo id={detail.id} name={detail.name} />
              <div>
                <h2>{detail.name}</h2>
                <p className="app-muted">{categoryName(detail.category)}</p>
              </div>
              <span className={`app-connect-pill app-connect-pill-${detail.status}`}>{t(availability(detail))}</span>
            </div>
            <p>{connectorDescription(detail, lang)}</p>
            {detail.account ? (
              <dl className="app-connect-facts">
                <div><dt>{t("conn.factAccount")}</dt><dd>{detail.account.accountLabels?.join(", ") || detail.account.accountLabel}</dd></div>
                <div><dt>{t("conn.access")}</dt><dd>{detail.account.access || t("conn.notRecorded")}</dd></div>
                <div><dt>{t("conn.scopes")}</dt><dd>{detail.account.scopes?.length ? detail.account.scopes.join(", ") : t("conn.noScopes")}</dd></div>
                <div><dt>{t("conn.lastTest")}</dt><dd>{detail.account.lastTestAt || t("conn.notTested")}</dd></div>
                <div><dt>{t("conn.lastActivity")}</dt><dd>{detail.account.lastUsedAt || t("conn.noActivityYet")}</dd></div>
                <div><dt>{t("conn.expiry")}</dt><dd>{detail.account.expiresAt || t("conn.notReported")}</dd></div>
                {detail.account.lastError ? <div><dt>{t("conn.lastError")}</dt><dd>{detail.account.lastError}</dd></div> : null}
              </dl>
            ) : (
              <p className="app-muted">{t("conn.noAccount")}</p>
            )}
            <h3>{t("conn.actions")}</h3>
            {detail.actions.length ? (
              <ul className="app-connect-activity">
                {detail.actions.map((action) => (
                  <li key={action.id}><span>{actionSummary(action.summary, lang)}</span><span className="app-muted">{action.tool} · {action.access}</span></li>
                ))}
              </ul>
            ) : <p className="app-muted">{t("conn.noExec")}</p>}
            <h3>{t("conn.usage")}</h3>
            <p className="app-muted">
              {t(detail.actions.length ? "conn.toolsLead" : "conn.noTool")}
            </p>
            {detail.missing?.length ? <p className="app-muted">{t("conn.notOpenLead")}</p> : null}
            {detail.setupNote && lang !== "vi" ? <p className="app-muted">{detail.setupNote}</p> : null}
            <h3>{t("conn.recent")}</h3>
            {activity.filter((event) => event.connectorId === detail.id).length === 0 ? <p className="app-muted">{t("conn.noAppActivity")}</p> : (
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
                <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void connectCredentials(detail)}>{t("conn.verify")}</button>
              </div>
            ) : null}
            {cardActions(detail, false)}
          </section>
        ) : null}

        {!detailId && tab === "discover" ? (
          <>
            <div className="app-connect-filters">
              <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder={t("conn.search")} aria-label={t("conn.search")} />
              <select value={category} onChange={(event) => setCategory(event.target.value)} aria-label={t("conn.catFilter")}>
                {categories.map((item) => <option key={item} value={item}>{item === "all" ? t("conn.allCats") : categoryName(item)}</option>)}
              </select>
              <select value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)} aria-label={t("conn.statusFilter")}>
                <option value="all">{t("conn.allStatuses")}</option>
                <option value="connected">{t("conn.connected")}</option>
                <option value="disconnected">{t("conn.notConnected")}</option>
                <option value="available">{t("conn.canConnect")}</option>
                <option value="needs_operator_credentials">{t("conn.notOpen")}</option>
                <option value="managed_in_shop">{t("conn.inSales")}</option>
                <option value="not_available">{t("conn.notAvailable")}</option>
                <option value="error">{t("conn.attention")}</option>
              </select>
              <select value={capability} onChange={(event) => setCapability(event.target.value)} aria-label={t("conn.capability")}>
                <option value="all">{t("conn.allCaps")}</option>
                <option value="read">{t("conn.canRead")}</option>
                <option value="write">{t("conn.canWrite")}</option>
                <option value="shop">{t("conn.inSales")}</option>
              </select>
              <label className="app-connect-check">
                <input type="checkbox" checked={popularOnly} onChange={(event) => setPopularOnly(event.target.checked)} />
                {t("conn.popular")}
              </label>
            </div>
            <p className="app-muted">{t("conn.shown").replace("{n}", String(rows.length))}</p>
            <ul className="app-connect-grid">{rows.map((row) => renderCard(row))}</ul>
          </>
        ) : null}

        {!detailId && tab === "mine" ? (
          connected.length === 0 ? <p className="app-muted">{t("conn.noneMine")}</p> : (
            <ul className="app-connect-grid">{connected.map((row) => renderCard(row, false))}</ul>
          )
        ) : null}

        {!detailId && tab === "categories" ? (
          <div className="app-connect-categories">
            {categories.filter((item) => item !== "all").map((item) => (
              <section key={item}>
                <h3>{categoryName(item)}</h3>
                <ul className="app-connect-grid">
                  {(catalog?.connectors || []).filter((row) => row.category === item).map((row) => renderCard(row))}
                </ul>
              </section>
            ))}
          </div>
        ) : null}

        {!detailId && tab === "activity" ? (
          activity.length === 0 ? <p className="app-muted">{t("conn.noActivity")}</p> : (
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
            <h3>{t("conn.scopes")}</h3>
            {connected.length === 0 ? <p className="app-muted">{t("conn.noGranted")}</p> : (
              <ul className="app-connect-activity">
                {connected.map((row) => (
                  <li key={row.id}>
                    <span>{row.name}</span>
                    <span>{row.account?.scopes?.length ? row.account.scopes.join(", ") : row.authType === "shop" ? t("conn.inSales") : t("conn.noScopes")}</span>
                  </li>
                ))}
              </ul>
            )}
            <h3>{t("conn.grants")}</h3>
            <p className="app-muted">{t("conn.grantsLead")}</p>
            {skills.length === 0 ? <p className="app-muted">{t("conn.noAgents")}</p> : (
              <div className="app-connect-fields">
                <select value={grantAgent} onChange={(event) => {
                  const next = event.target.value;
                  setGrantAgent(next);
                  const saved = grants[next];
                  setGrantLimit(Array.isArray(saved));
                  setGrantPicks(saved || []);
                }} aria-label={t("conn.grantAgent")}>
                  <option value="">{t("conn.chooseAgent")}</option>
                  {skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{agentName(skill.name, lang)}</option>)}
                </select>
                {grantAgent ? (
                  <>
                    <label>
                      <input type="checkbox" checked={grantLimit} onChange={(event) => setGrantLimit(event.target.checked)} />
                      {t("conn.limitAgent")}
                    </label>
                    {grantLimit ? [...(catalog?.connectors || []).filter((row) => row.implemented).map((row) => ({ id: row.id, name: row.name })), { id: "mcp", name: t("conn.mcp") }].map((row) => (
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
                          setNote(t("conn.grantSaved"));
                        }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                      }}
                    >
                      {t("conn.saveGrant")}
                    </button>
                  </>
                ) : null}
              </div>
            )}
          </>
        ) : null}

        {!detailId && tab === "setup" ? (
          <section>
            <h3>{t("conn.opSetup")}</h3>
            <p className="app-muted">{t("connections.oauthLead")}</p>
            <p>Callback URL: {catalog?.callbackUrl || "–"}</p>
            <p>Google callback URL: {catalog?.googleCallbackUrl || catalog?.callbackUrl || "–"}</p>
            <form className="app-connect-fields" onSubmit={(event) => {
              event.preventDefault();
              setBusy("oauth-app");
              setError("");
              saveConnectOauthApp(apiKey, { provider: oauthProvider, clientId: oauthClientId, clientSecret: oauthClientSecret })
                .then(() => { setOauthClientSecret(""); setNote(t("connections.oauthApp")); return reload(); })
                .catch((err: unknown) => setError(connectError(err)))
                .finally(() => setBusy(""));
            }}>
              <select value={oauthProvider} onChange={(event) => setOauthProvider(event.target.value)} aria-label={t("conn.oauthProvider")}>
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
                  <span>{row.missing?.length ? `${t("conn.missing")} ${row.missing.join(", ")}` : row.status === "needs_operator_credentials" ? t("conn.notOpen") : t("conn.opOk")}</span>
                </li>
              ))}
            </ul>
            <h3>{t("conn.mcp")}</h3>
            <p className="app-muted">{t("conn.mcpLead")}</p>
            <div className="app-connect-fields">
              <input value={mcpName} onChange={(event) => setMcpName(event.target.value)} placeholder={t("conn.mcpName")} aria-label={t("conn.mcpNameLabel")} />
              <input value={mcpUrl} onChange={(event) => setMcpUrl(event.target.value)} placeholder="https://mcp.example.com" aria-label={t("conn.mcpUrl")} />
              <input value={mcpToken} onChange={(event) => setMcpToken(event.target.value)} placeholder={t("conn.mcpToken")} aria-label={t("conn.mcpTokenLabel")} type="password" />
              <button
                type="button"
                className="app-card-action"
                disabled={Boolean(busy)}
                onClick={() => {
                  setBusy("mcp");
                  setError("");
                  void connectMcpServer(apiKey, { name: mcpName, url: mcpUrl, token: mcpToken })
                    .then(async (result) => {
                      setNote(t("conn.mcpAdded").replace("{name}", result.server.name).replace("{n}", String(result.server.tools.length)));
                      setMcpToken("");
                      await reload();
                    })
                    .catch((err: unknown) => setError(connectError(err)))
                    .finally(() => setBusy(""));
                }}
              >
                {t("conn.mcpAdd")}
              </button>
            </div>
            <ul className="app-connect-grid">
              {(catalog?.mcpServers || []).map((server) => (
                <li key={server.id} className="app-connect-card">
                  <strong>{server.name}</strong>
                  <p className="app-muted">{server.url}</p>
                  <p className="app-connect-status">{server.status === "connected" ? t("conn.connected") : server.status}</p>
                  {server.needsReview ? <p className="app-connect-status">{t("conn.mcpChanged")}</p> : null}
                  {server.tools.length ? (
                    <ul className="app-connect-tools">
                      {server.tools.map((tool) => (
                        <li key={tool.name}>
                          <strong>{tool.name}</strong>
                          {tool.review ? <span className="app-connect-status"> {t("conn.mcpPaused")}</span> : null}
                          {tool.description ? <p className="app-muted">{tool.description}</p> : null}
                          {tool.readOnly && !tool.review ? (
                            <label>
                              <input
                                type="checkbox"
                                checked={Boolean(tool.autoRun)}
                                disabled={Boolean(busy)}
                                onChange={(event) => void changeMcp(server.id, () => setMcpAutoRun(apiKey, server.id, tool.name, event.target.checked))}
                              />{" "}
                              {t("conn.mcpAutoRun")}
                            </label>
                          ) : null}
                        </li>
                      ))}
                    </ul>
                  ) : <p className="app-muted">{t("conn.mcpNoTools")}</p>}
                  <div className="app-card-actions">
                    {server.needsReview ? (
                      <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => void changeMcp(server.id, () => acceptMcpTools(apiKey, server.id))}>
                        {t("conn.mcpAccept")}
                      </button>
                    ) : null}
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => {
                      setBusy(server.id);
                      void testMcpServer(apiKey, server.id).then(async (result) => {
                        if (!result.ok) throw new Error(result.error || t("conn.mcpFail"));
                        setNote(result.changed?.length ? t("conn.mcpChanged") : t("conn.mcpOk").replace("{name}", server.name));
                        await reload();
                      }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                    }}>{t("connections.test")}</button>
                    <button type="button" className="app-card-action" disabled={Boolean(busy)} onClick={() => {
                      setBusy(server.id);
                      void disconnectMcpServer(apiKey, server.id).then(async () => {
                        setNote(t("conn.removed").replace("{name}", server.name));
                        await reload();
                      }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
                    }}>{t("connections.disconnect")}</button>
                  </div>
                </li>
              ))}
            </ul>
            <h3>{t("conn.hook")}</h3>
            <p className="app-muted">{t("conn.hookLead")}</p>
            {catalog?.webhook?.path ? <p>{t("conn.hookPath")} {catalog.webhook.path}</p> : <p className="app-muted">{t("conn.hookNone")}</p>}
            {hookSecret ? <p className="app-connect-note">{t("conn.hookCopy")} {hookSecret}</p> : null}
            <button
              type="button"
              className="app-card-action"
              disabled={Boolean(busy)}
              onClick={() => {
                setBusy("hook");
                void rotateConnectWebhook(apiKey).then(async (result) => {
                  setHookSecret(result.secret || "");
                  setNote(t("conn.hookMade"));
                  await reload();
                }).catch((err: unknown) => setError(connectError(err))).finally(() => setBusy(""));
              }}
            >
              {catalog?.webhook?.secretSet ? t("conn.hookRotate") : t("conn.hookCreate")}
            </button>
          </section>
        ) : null}

        {wizard && wizardRow ? (
          <div className="app-connect-wizard" role="dialog" aria-modal="true" aria-labelledby="connect-wizard-title">
            <div className="app-connect-wizard-card">
              <p className="app-muted">{t("conn.step").replace("{n}", String(wizard.step))}</p>
              <h3 id="connect-wizard-title">{t("connections.connect")} {wizardRow.name}</h3>
              {wizard.step === 1 ? <p>{connectorDescription(wizardRow, lang)}</p> : null}
              {wizard.step === 2 ? (
                <p>
                  {t("conn.wizardUse")}
                  {wizardRow.actions.length ? ` ${wizardRow.actions.map((action) => actionSummary(action.summary, lang)).join(" · ")}. ` : " "}
                  {t("conn.wizardApproval")}
                </p>
              ) : null}
              {wizard.step === 3 ? (
                wizardRow.status === "needs_operator_credentials" ? (
                  <p>{t("conn.notOpenLead")}</p>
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
                    {t("conn.access")}
                    <select value={wizard.access} onChange={(event) => setWizard({ ...wizard, access: event.target.value === "read_write" ? "read_write" : "read" })}>
                      <option value="read">{t("conn.read")}</option>
                      {wizardRow.permissions.includes("write") ? <option value="read_write">{t("conn.readWrite")}</option> : null}
                    </select>
                  </label>
                )
              ) : null}
              {wizard.step === 4 ? (
                <p>
                  {wizardRow.status === "needs_operator_credentials"
                    ? t("conn.notOpenLead")
                    : wizardRow.authType === "oauth2"
                    ? t("conn.goOauth")
                    : t("conn.goKey")}
                </p>
              ) : null}
              <div className="app-card-actions">
                <button type="button" className="app-card-action" onClick={() => setWizard(null)}>{t("company.cancel")}</button>
                {wizard.step > 1 ? <button type="button" className="app-card-action" onClick={() => setWizard({ ...wizard, step: wizard.step - 1 })}>{t("conn.back2")}</button> : null}
                {wizard.step < 4 ? <button type="button" className="app-card-action" onClick={() => setWizard({ ...wizard, step: wizard.step + 1 })}>{t("conn.continue")}</button> : null}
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
                    {wizardRow.authType === "oauth2" ? t("conn.openAuth") : t("conn.verify")}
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

import { FormEvent, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  appendAgentSessionMessage,
  askNarna,
  cancelAskTurn,
  createAgentSession,
  createCompanyObjective,
  delegateCompanyObjective,
  deleteAgentSession,
  deployCompany,
  fetchAccountMe,
  fetchAgentModelCatalog,
  fetchAgentSkillMarkdown,
  fetchCompany,
  fetchWorkforce,
  getAgentSession,
  listAgentSessions,
  listAgentSkills,
  listArtifacts,
  listCompanies,
  listCompanyTemplates,
  listKnowledgeDocs,
  listScopedMemory,
  listWorkflows,
  loginWithPassword,
  regenerateAgentSession,
  renameAgentSession,
  runWorkflow,
  signupAccount,
  uploadKnowledgeFile,
  type AgentAskResponse,
  type AgentModelChoice,
  type AgentSessionSummary,
  type CompanySnapshot,
  type CompanyTemplate,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import "./app.css";

const KEY = "uap_api_key";
const MODEL_KEY = "narna_app_model";
const THEME_KEY = "narna_app_theme";
const SIDEBAR_KEY = "narna_app_sidebar";
const MAX_FILES = 3;
const MAX_FILE_BYTES = 200_000;
const TEXT_EXT = /\.(txt|md|csv|json|ya?ml)$/i;

type Mode = "chat" | "agent" | "company";
type ChatItem = { role: "user" | "assistant"; text: string; meta?: AgentAskResponse };
type Skill = { skillId: string; name: string; tags?: string[] };

const STARTERS = [
  "Compare two options and recommend one",
  "Turn this idea into a short checklist",
  "Explain a risk and how to reduce it",
];

function storedKey(): string {
  return localStorage.getItem(KEY) || "";
}

function errorText(error: unknown): string {
  if (error instanceof Error) return error.message;
  return String(error);
}

function routeMode(pathname: string): "chat" | "agents" | "agent" | "companies" | "company" | "workflows" | "knowledge" | "integrations" | "settings" {
  if (pathname.startsWith("/app/agents/")) return "agent";
  if (pathname.startsWith("/app/agents")) return "agents";
  if (pathname.startsWith("/app/companies/")) return "company";
  if (pathname.startsWith("/app/companies")) return "companies";
  if (pathname.startsWith("/app/workflows")) return "workflows";
  if (pathname.startsWith("/app/knowledge")) return "knowledge";
  if (pathname.startsWith("/app/integrations")) return "integrations";
  if (pathname.startsWith("/app/settings")) return "settings";
  return "chat";
}

export default function AppWorkspace() {
  const navigate = useNavigate();
  const location = useLocation();
  const params = useParams();
  const page = routeMode(location.pathname);
  const conversationId = params.conversationId;
  const agentId = params.agentId;
  const companyId = params.companyId;

  const [apiKey, setApiKey] = useState(storedKey);
  const [theme, setTheme] = useState<"light" | "dark">(() => (localStorage.getItem(THEME_KEY) === "dark" ? "dark" : "light"));
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(SIDEBAR_KEY) === "1");
  const [drawer, setDrawer] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [companies, setCompanies] = useState<CompanySnapshot[]>([]);
  const [templates, setTemplates] = useState<CompanyTemplate[]>([]);
  const [models, setModels] = useState<AgentModelChoice[]>([]);
  const [modelId, setModelId] = useState(() => localStorage.getItem(MODEL_KEY) || "");
  const [liveAvailable, setLiveAvailable] = useState(false);
  const [mode, setMode] = useState<Mode>("chat");
  const [skillId, setSkillId] = useState("");
  const [companyChoice, setCompanyChoice] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<Array<{ name: string; text: string }>>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [streamText, setStreamText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const [lastUser, setLastUser] = useState("");
  const [runStatus, setRunStatus] = useState("");
  const [runProgress, setRunProgress] = useState<string[]>([]);
  const [menuId, setMenuId] = useState<string | null>(null);
  const [skillMarkdown, setSkillMarkdown] = useState("");
  const [artifacts, setArtifacts] = useState<Array<{ artifactId: string; title: string }>>([]);
  const [memories, setMemories] = useState<Array<{ memoryId: string; text: string }>>([]);
  const [activeSessionId, setActiveSessionId] = useState(conversationId || "");
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef<string>("");
  const logRef = useRef<HTMLDivElement>(null);

  const selectedModel = models.find((model) => model.id === modelId) || models[0];
  const selectedSkill = skills.find((skill) => skill.skillId === (agentId || skillId));
  const selectedCompany = companies.find((company) => company.companyId === (companyId || companyChoice));

  useEffect(() => {
    document.documentElement.dataset.appTheme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  const refreshSessions = (search = query) => {
    if (!apiKey) return;
    listAgentSessions(apiKey, search || undefined)
      .then((rows) => setSessions(rows.filter((session) => session.channel !== "company-ceo")))
      .catch((err) => setError(errorText(err)));
  };

  useEffect(() => {
    if (!apiKey) return;
    refreshSessions();
    listAgentSkills(apiKey).then(setSkills).catch(() => setSkills([]));
    listCompanies(apiKey).then((rows) => {
      setCompanies(rows);
      if (rows[0] && !companyChoice) setCompanyChoice(rows[0].companyId);
    }).catch(() => setCompanies([]));
    listCompanyTemplates().then(setTemplates).catch(() => setTemplates([]));
    fetchAgentModelCatalog(apiKey)
      .then((catalog) => {
        setModels(catalog.models);
        setLiveAvailable(catalog.liveAvailable);
        const saved = localStorage.getItem(MODEL_KEY) || "";
        const next = catalog.models.find((model) => model.id === saved) || catalog.models[0];
        if (next) {
          setModelId(next.id);
          localStorage.setItem(MODEL_KEY, next.id);
        }
      })
      .catch((err) => setError(errorText(err)));
  }, [apiKey]);

  useEffect(() => {
    if (conversationId) setActiveSessionId(conversationId);
  }, [conversationId]);

  useEffect(() => {
    if ((page === "company" || page === "agent") && !busy) {
      setActiveSessionId("");
    }
  }, [page, companyId, agentId]);

  useEffect(() => {
    const sessionId = conversationId || (page === "company" || page === "agent" ? activeSessionId : "");
    if (!apiKey || !sessionId) {
      if (!sessionId) setItems([]);
      return;
    }
    let cancelled = false;
    setLoadingSession(true);
    getAgentSession(sessionId, apiKey)
      .then((session) => {
        if (cancelled) return;
        setItems((session.messages || [])
          .filter((message) => message.role === "user" || message.role === "assistant")
          .map((message) => ({
            role: message.role === "user" ? "user" : "assistant",
            text: message.content || "",
            meta: message.meta as AgentAskResponse | undefined,
          })));
        const companyMessage = (session.messages || []).some((message) => (message.meta as { mode?: string } | undefined)?.mode === "company");
        if (companyMessage && !companyId) setMode("company");
      })
      .catch((err) => {
        if (!cancelled) setError(errorText(err));
      })
      .finally(() => {
        if (!cancelled) setLoadingSession(false);
      });
    return () => {
      cancelled = true;
    };
  }, [apiKey, conversationId, activeSessionId, page, companyId]);

  useEffect(() => {
    if (!apiKey || !agentId) {
      setSkillMarkdown("");
      return;
    }
    fetchAgentSkillMarkdown(agentId, apiKey).then(setSkillMarkdown).catch(() => setSkillMarkdown(""));
  }, [apiKey, agentId]);

  useEffect(() => {
    if (!apiKey || !contextOpen) return;
    listArtifacts(apiKey).then(setArtifacts).catch(() => setArtifacts([]));
    listScopedMemory(apiKey).then((rows) => setMemories(rows.slice(0, 8))).catch(() => setMemories([]));
  }, [apiKey, contextOpen]);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [items, streamText, status]);

  useEffect(() => {
    if (agentId) {
      setMode("agent");
      setSkillId(agentId);
    }
    if (companyId) {
      setMode("company");
      setCompanyChoice(companyId);
    }
  }, [agentId, companyId]);

  const filteredSessions = useMemo(() => sessions, [sessions]);

  const stop = () => {
    abortRef.current?.abort();
    if (turnRef.current) void cancelAskTurn(turnRef.current, apiKey).catch(() => undefined);
    setBusy(false);
    setStatus("");
  };

  const onFiles = async (list: FileList | null) => {
    if (!list?.length) return;
    const incoming = [...list];
    if (files.length + incoming.length > MAX_FILES) {
      setError(`Attach up to ${MAX_FILES} files.`);
      return;
    }
    try {
      const next: Array<{ name: string; text: string }> = [];
      for (const file of incoming) {
        if (!TEXT_EXT.test(file.name)) {
          setError("Only .txt, .md, .csv, .json, .yaml, and .yml files can be attached.");
          return;
        }
        if (file.size > MAX_FILE_BYTES) {
          setError(`${file.name} is larger than 200 KB.`);
          return;
        }
        const text = (await file.text()).slice(0, 12000);
        next.push({ name: file.name, text });
        await uploadKnowledgeFile({ filename: file.name, text, visibility: "private" }, apiKey).catch(() => undefined);
      }
      setFiles((prev) => [...prev, ...next]);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  };

  const runAsk = async (message: string, skill?: string) => {
    if (!liveAvailable || !selectedModel) {
      setError("No live model is configured for this account.");
      return;
    }
    setBusy(true);
    setError(null);
    setLastUser(message);
    setItems((prev) => [...prev, { role: "user", text: message }]);
    setInput("");
    setStreamText("");
    setStatus("Reading the request");
    const controller = new AbortController();
    abortRef.current = controller;
    turnRef.current = "";
    try {
      const response = await askNarna(message, {
        apiKey,
        sessionId: activeSessionId || conversationId,
        files,
        skillId: skill || undefined,
        llmProvider: selectedModel.provider,
        llmModel: selectedModel.model || undefined,
        signal: controller.signal,
        onStatus: (phase) => setStatus(phase === "reason" ? "Working" : "Reading the request"),
        onTurn: (turnId) => {
          turnRef.current = turnId;
        },
        onToken: (text) => setStreamText((prev) => prev + text),
      });
      setFiles([]);
      setStreamText("");
      setItems((prev) => [...prev, { role: "assistant", text: response.answer, meta: response }]);
      refreshSessions();
      if (response.sessionId) {
        setActiveSessionId(response.sessionId);
        if (response.sessionId !== conversationId) navigate(`/app/chat/${response.sessionId}`);
      }
    } catch (err) {
      if (!(controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError"))) {
        setError(errorText(err));
      }
    } finally {
      setBusy(false);
      setStatus("");
    }
  };

  const pollRun = async (runId: string) => {
    for (let i = 0; i < 30; i += 1) {
      const run = await fetchWorkforce(runId, apiKey);
      setRunStatus(run.status);
      setRunProgress((run.progress || []).map((row) => row.text));
      if (run.status === "done" || run.status === "error" || run.status === "cancelled") return run;
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
    }
    return null;
  };

  const runCompany = async (message: string) => {
    const company = selectedCompany;
    if (!company) {
      setError("Create or select an AI Company before delegating work.");
      return;
    }
    setBusy(true);
    setError(null);
    setLastUser(message);
    setItems((prev) => [...prev, { role: "user", text: message }]);
    setInput("");
    setRunStatus("");
    setRunProgress([]);
    try {
      let sessionId = activeSessionId || conversationId || "";
      if (!sessionId) {
        const created = await createAgentSession(apiKey, { channel: "app-company", title: message.slice(0, 80) });
        sessionId = created.sessionId;
      }
      await appendAgentSessionMessage(sessionId, { role: "user", content: message, meta: { mode: "company", companyId: company.companyId } }, apiKey);
      const objective = await createCompanyObjective(company.companyId, { title: message.slice(0, 160), detail: message }, apiKey);
      setRunStatus("objective created");
      const delegated = await delegateCompanyObjective(company.companyId, { objectiveId: objective.objectiveId, runWorkforce: true }, apiKey);
      const runId = delegated.company.delegations?.[0]?.workforceRunId || delegated.company.workforceRuns?.[0]?.runId;
      setRunStatus(runId ? "delegated" : "delegation recorded");
      const accepted = runId
        ? `The company accepted the objective and started workforce run ${runId}.`
        : "The company recorded the objective. No workforce run id was returned.";
      setItems((prev) => [...prev, { role: "assistant", text: accepted }]);
      await appendAgentSessionMessage(sessionId, { role: "assistant", content: accepted, meta: { mode: "company", companyId: company.companyId, runId } }, apiKey);
      if (runId) {
        const run = await pollRun(runId);
        const latest = await fetchCompany(company.companyId, apiKey);
        setCompanies((prev) => prev.map((row) => (row.companyId === latest.companyId ? latest : row)));
        const lines = (run?.outputs || []).map((row) => `${row.title || row.role || "Agent"}: ${row.answer || ""}`.trim());
        const trial = lines.some((line) => line.includes("Chưa kết nối mô hình trực tiếp"));
        const summary = run
          ? [
              `Workforce run ${runId} ended with status ${run.status}.`,
              trial ? "No live model was configured, so the runtime returned trial replies." : "",
              ...lines,
            ].filter(Boolean).join("\n\n")
          : `Workforce run ${runId} is still running.`;
        setItems((prev) => [...prev, { role: "assistant", text: summary }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: company.companyId, runId, status: run?.status } }, apiKey);
      }
      refreshSessions();
      setActiveSessionId(sessionId);
      if (sessionId !== conversationId) navigate(`/app/chat/${sessionId}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submit = () => {
    const message = input.trim();
    if (!message || busy) return;
    if (mode === "agent") {
      if (!skillId && !agentId) {
        setError("Select an agent before assigning the task.");
        return;
      }
      void runAsk(message, agentId || skillId);
      return;
    }
    if (mode === "company") {
      void runCompany(message);
      return;
    }
    void runAsk(message);
  };

  const regenerate = async (index: number) => {
    const sessionId = activeSessionId || conversationId;
    if (!sessionId || busy) return;
    const previous = items.slice(0, index).reverse().find((item) => item.role === "user");
    if (mode === "company" && previous) {
      setItems((prev) => prev.slice(0, Math.max(0, index - 1)));
      await runCompany(previous.text);
      return;
    }
    try {
      const next = await regenerateAgentSession(sessionId, index, apiKey);
      setItems((prev) => prev.slice(0, index));
      await runAsk(next.message);
    } catch (err) {
      setError(errorText(err));
    }
  };

  if (!apiKey) {
    return <LoginScreen onReady={(key) => { localStorage.setItem(KEY, key); setApiKey(key); }} theme={theme} />;
  }

  return (
    <div className={`narna-app ${collapsed ? "is-collapsed" : ""} ${drawer ? "drawer-open" : ""}`} data-theme={theme}>
      <aside className="app-sidebar">
        <div className="app-brand">
          <button type="button" className="app-icon" onClick={() => { setCollapsed((value) => { localStorage.setItem(SIDEBAR_KEY, value ? "0" : "1"); return !value; }); }} aria-label="Toggle sidebar">☰</button>
          <Link to="/app" className="app-wordmark">NARNA</Link>
        </div>
        <button type="button" className="app-new" onClick={() => { setItems([]); setFiles([]); setActiveSessionId(""); setMode("chat"); navigate("/app"); setDrawer(false); }}>New chat</button>
        <label className="app-search">
          <span className="sr-only">Search conversations</span>
          <input value={query} onChange={(event) => { setQuery(event.target.value); refreshSessions(event.target.value); }} placeholder="Search conversations" />
        </label>
        <nav className="app-history" aria-label="Recent conversations">
          {filteredSessions.length === 0 && <p className="app-muted">No conversations yet.</p>}
          {filteredSessions.map((session) => (
            <div key={session.sessionId} className={`app-history-row ${conversationId === session.sessionId ? "active" : ""}`}>
              <button type="button" onClick={() => { navigate(`/app/chat/${session.sessionId}`); setDrawer(false); }}>
                <strong>{session.title || "Untitled"}</strong>
                <span>{session.preview || ""}</span>
              </button>
              <button type="button" className="app-icon" aria-label="Conversation actions" onClick={() => setMenuId(menuId === session.sessionId ? null : session.sessionId)}>•••</button>
              {menuId === session.sessionId && (
                <div className="app-menu">
                  <button type="button" onClick={() => {
                    const title = window.prompt("Rename conversation", session.title || "");
                    if (!title?.trim()) return;
                    void renameAgentSession(session.sessionId, title.trim(), apiKey).then(() => refreshSessions()).catch((err) => setError(errorText(err)));
                    setMenuId(null);
                  }}>Rename</button>
                  <button type="button" onClick={() => {
                    if (!window.confirm("Delete this conversation?")) return;
                    void deleteAgentSession(session.sessionId, apiKey).then(() => {
                      refreshSessions();
                      if (conversationId === session.sessionId) navigate("/app");
                    }).catch((err) => setError(errorText(err)));
                    setMenuId(null);
                  }}>Delete</button>
                </div>
              )}
            </div>
          ))}
        </nav>
        <nav className="app-links" aria-label="Workspace">
          <Link to="/app/companies" onClick={() => setDrawer(false)}>AI Companies</Link>
          <Link to="/app/agents" onClick={() => setDrawer(false)}>My Agents</Link>
          <Link to="/app/workflows" onClick={() => setDrawer(false)}>Workflows</Link>
          <Link to="/app/knowledge" onClick={() => setDrawer(false)}>Knowledge / Files</Link>
          <Link to="/app/integrations" onClick={() => setDrawer(false)}>Integrations</Link>
          <Link to="/app/settings" onClick={() => setDrawer(false)}>Settings</Link>
          <Link to="/shop">Shop workspace</Link>
        </nav>
        <div className="app-account">
          <span>{apiKey.slice(0, 8)}…</span>
          <button type="button" onClick={() => { localStorage.removeItem(KEY); setApiKey(""); }}>Sign out</button>
        </div>
      </aside>

      <section className="app-main">
        <header className="app-top">
          <button type="button" className="app-icon app-drawer-btn" onClick={() => setDrawer((value) => !value)} aria-label="Open navigation">☰</button>
          <div>
            <p className="app-kicker">AI Workspace</p>
            <h1>{page === "chat" ? "Chat" : page === "agent" ? (selectedSkill?.name || "Agent") : page === "agents" ? "Agents" : page === "company" ? (selectedCompany?.name || "AI Company") : page === "companies" ? "AI Companies" : page === "workflows" ? "Workflows" : page === "knowledge" ? "Knowledge" : page === "integrations" ? "Integrations" : page === "settings" ? "Settings" : page}</h1>
          </div>
          <button type="button" onClick={() => setContextOpen((value) => !value)}>{contextOpen ? "Hide context" : "Context"}</button>
        </header>

        {error && <div className="app-error" role="alert">{error}<button type="button" onClick={() => lastUser && (mode === "company" ? void runCompany(lastUser) : void runAsk(lastUser, mode === "agent" ? skillId : undefined))}>Retry</button></div>}

        {page === "chat" || page === "agent" || page === "company" ? (
          <ChatPane
            page={page}
            loading={loadingSession}
            items={items}
            streamText={streamText}
            status={status}
            busy={busy}
            input={input}
            setInput={setInput}
            files={files}
            setFiles={setFiles}
            models={models}
            modelId={selectedModel?.id || ""}
            setModelId={(id) => { setModelId(id); localStorage.setItem(MODEL_KEY, id); }}
            liveAvailable={liveAvailable}
            mode={mode}
            setMode={setMode}
            skills={skills}
            skillId={skillId}
            setSkillId={setSkillId}
            companies={companies}
            companyChoice={companyChoice}
            setCompanyChoice={setCompanyChoice}
            selectedSkill={selectedSkill}
            skillMarkdown={skillMarkdown}
            selectedCompany={selectedCompany}
            onFiles={onFiles}
            onSubmit={submit}
            onStop={stop}
            onCopy={(text) => void navigator.clipboard.writeText(text)}
            onRegenerate={(index) => void regenerate(index)}
            logRef={logRef}
            starters={STARTERS}
          />
        ) : null}

        {page === "agents" && (
          <div className="app-panel">
            <h2>My Agents</h2>
            {skills.length === 0 && <p className="app-muted">No agents are installed in this workspace.</p>}
            <ul className="app-cards">
              {skills.map((skill) => (
                <li key={skill.skillId}>
                  <Link to={`/app/agents/${skill.skillId}`}>
                    <strong>{skill.name}</strong>
                    <span>{(skill.tags || []).join(" · ") || "No tags recorded"}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        )}

        {page === "companies" && (
          <CompaniesPane
            companies={companies}
            templates={templates}
            onOpen={(id) => navigate(`/app/companies/${id}`)}
            onDeploy={async (templateId, name) => {
              const company = await deployCompany({ templateId, name }, apiKey);
              setCompanies((prev) => [company, ...prev]);
              navigate(`/app/companies/${company.companyId}`);
            }}
          />
        )}

        {page === "workflows" && <WorkflowsPane apiKey={apiKey} />}
        {page === "knowledge" && <KnowledgePane apiKey={apiKey} />}
        {page === "integrations" && (
          <div className="app-panel">
            <h2>Integrations</h2>
            <p>Channel connections stay in the shop workspace, where connection status is reported from the existing adapters.</p>
            <Link to="/shop?tab=sc-integrations">Open integrations</Link>
          </div>
        )}
        {page === "settings" && (
          <div className="app-panel">
            <label className="app-setting">
              Theme
              <select value={theme} onChange={(event) => setTheme(event.target.value === "dark" ? "dark" : "light")}>
                <option value="light">Light</option>
                <option value="dark">Dark</option>
              </select>
            </label>
            <p><Link to="/settings/models">Model provider settings</Link></p>
            <p className="app-muted">Provider keys stay on the server or in the existing model settings. This page does not display secret values.</p>
          </div>
        )}
      </section>

      {contextOpen && (
        <aside className="app-context">
          <h2>Context</h2>
          <p><strong>Mode</strong> {mode}</p>
          <p><strong>Model</strong> {selectedModel ? selectedModel.label : "No live model"}</p>
          {selectedSkill && <p><strong>Agent</strong> {selectedSkill.name}</p>}
          {selectedCompany && <p><strong>Company</strong> {selectedCompany.name}</p>}
          {runStatus && <p><strong>Run status</strong> {runStatus}</p>}
          {runProgress.length > 0 && <ul>{runProgress.map((line) => <li key={line}>{line}</li>)}</ul>}
          {items[items.length - 1]?.meta?.decisionId && <p><strong>Decision</strong> {items[items.length - 1]?.meta?.decisionId}</p>}
          <h3>Artifacts</h3>
          {artifacts.length === 0 && <p className="app-muted">No artifacts in this workspace.</p>}
          <ul>{artifacts.slice(0, 8).map((row) => <li key={row.artifactId}>{row.title}</li>)}</ul>
          <h3>Memory</h3>
          {memories.length === 0 && <p className="app-muted">No scoped memory recorded.</p>}
          <ul>{memories.map((row) => <li key={row.memoryId}>{row.text}</li>)}</ul>
        </aside>
      )}
    </div>
  );
}

function LoginScreen({ onReady, theme }: { onReady: (key: string) => void; theme: string }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [accessKey, setAccessKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent, kind: "login" | "signup") => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const result = kind === "signup"
        ? await signupAccount(email, undefined, undefined, password)
        : await loginWithPassword(email, password);
      onReady(result.apiKey);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="narna-app app-login" data-theme={theme}>
      <form className="app-login-card" onSubmit={(event) => void submit(event, "login")}>
        <p className="app-kicker">NARNA</p>
        <h1>Sign in to the AI Workspace</h1>
        <label>Email<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" required /></label>
        <label>Password<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" required minLength={8} /></label>
        {error && <p className="app-error">{error}</p>}
        <button type="submit" disabled={busy}>Sign in</button>
        <button type="button" disabled={busy} onClick={(event) => void submit(event, "signup")}>Create account</button>
        <label>Or paste an access key
          <input value={accessKey} onChange={(event) => setAccessKey(event.target.value)} />
        </label>
        <button type="button" disabled={busy} onClick={() => {
          const key = accessKey.trim();
          if (!key) return;
          setBusy(true);
          setError(null);
          void fetchAccountMe(key).then(() => onReady(key)).catch((err) => setError(errorText(err))).finally(() => setBusy(false));
        }}>Use access key</button>
      </form>
    </div>
  );
}

function ChatPane(props: {
  page: string;
  loading: boolean;
  items: ChatItem[];
  streamText: string;
  status: string;
  busy: boolean;
  input: string;
  setInput: (value: string) => void;
  files: Array<{ name: string; text: string }>;
  setFiles: (files: Array<{ name: string; text: string }>) => void;
  models: AgentModelChoice[];
  modelId: string;
  setModelId: (id: string) => void;
  liveAvailable: boolean;
  mode: Mode;
  setMode: (mode: Mode) => void;
  skills: Skill[];
  skillId: string;
  setSkillId: (id: string) => void;
  companies: CompanySnapshot[];
  companyChoice: string;
  setCompanyChoice: (id: string) => void;
  selectedSkill?: Skill;
  skillMarkdown: string;
  selectedCompany?: CompanySnapshot;
  onFiles: (list: FileList | null) => void;
  onSubmit: () => void;
  onStop: () => void;
  onCopy: (text: string) => void;
  onRegenerate: (index: number) => void;
  logRef: RefObject<HTMLDivElement>;
  starters: string[];
}) {
  const empty = props.items.length === 0 && !props.streamText && !props.loading;
  return (
    <div className="app-chat">
      <div className="app-log" ref={props.logRef}>
        {props.loading && <p className="app-muted">Loading conversation…</p>}
        {empty && (
          <div className="app-welcome">
            <p className="app-kicker">NARNA</p>
            <h2>What should we work on?</h2>
            <p>Chat with a configured model, assign an agent, or delegate to an AI Company.</p>
            <div className="app-starters">
              {props.starters.map((starter) => (
                <button key={starter} type="button" onClick={() => props.setInput(starter)}>{starter}</button>
              ))}
            </div>
          </div>
        )}
        {props.items.map((item, index) => (
          <article key={`${item.role}-${index}`} className={`app-msg ${item.role}`}>
            <AskMarkdown source={item.text} />
            {item.role === "assistant" && (
              <div className="app-msg-actions">
                <button type="button" onClick={() => props.onCopy(item.text)}>Copy</button>
                <button type="button" onClick={() => props.onRegenerate(index)}>Regenerate</button>
              </div>
            )}
          </article>
        ))}
        {props.streamText && <article className="app-msg assistant"><AskMarkdown source={props.streamText} /></article>}
        {props.status && <p className="app-muted">{props.status}</p>}
      </div>
      <form className="app-composer" onSubmit={(event) => { event.preventDefault(); props.onSubmit(); }}>
        <div className="app-composer-tools">
          <select value={props.mode} onChange={(event) => props.setMode(event.target.value as Mode)} aria-label="Execution mode">
            <option value="chat">AI Chat</option>
            <option value="agent">Agent</option>
            <option value="company">AI Company</option>
          </select>
          <select value={props.modelId} onChange={(event) => props.setModelId(event.target.value)} aria-label="Model" disabled={!props.liveAvailable}>
            {!props.liveAvailable && <option value="">No live model configured</option>}
            {props.models.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
          </select>
          {props.mode === "agent" && (
            <select value={props.skillId} onChange={(event) => props.setSkillId(event.target.value)} aria-label="Agent">
              <option value="">Select an agent</option>
              {props.skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
            </select>
          )}
          {props.mode === "company" && (
            <select value={props.companyChoice} onChange={(event) => props.setCompanyChoice(event.target.value)} aria-label="AI Company">
              <option value="">Select a company</option>
              {props.companies.map((company) => <option key={company.companyId} value={company.companyId}>{company.name}</option>)}
            </select>
          )}
        </div>
        {props.selectedSkill && props.mode === "agent" && (
          <div className="app-agent-card">
            <p className="app-muted">Agent {props.selectedSkill.name}. Tags: {(props.selectedSkill.tags || []).join(", ") || "none recorded"}. The task runs through the existing Ask runtime with this skill.</p>
            {props.skillMarkdown && <pre>{props.skillMarkdown.slice(0, 1200)}</pre>}
          </div>
        )}
        {props.selectedCompany && props.mode === "company" && (
          <p className="app-muted">AI Company {props.selectedCompany.name}. Progress shows only states returned by the company runtime.</p>
        )}
        {props.files.length > 0 && (
          <ul className="app-files">
            {props.files.map((file) => (
              <li key={file.name}>{file.name}<button type="button" onClick={() => props.setFiles(props.files.filter((row) => row.name !== file.name))}>Remove</button></li>
            ))}
          </ul>
        )}
        <textarea
          value={props.input}
          onChange={(event) => props.setInput(event.target.value)}
          placeholder={props.mode === "company" || props.liveAvailable ? "Message NARNA" : "No live model is configured"}
          rows={3}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              props.onSubmit();
            }
          }}
        />
        <div className="app-composer-actions">
          <label className="app-attach">
            Attach
            <input type="file" multiple accept=".txt,.md,.csv,.json,.yaml,.yml" onChange={(event) => { props.onFiles(event.target.files); event.target.value = ""; }} />
          </label>
          {props.busy ? <button type="button" onClick={props.onStop}>Stop</button> : <button type="submit" disabled={props.mode !== "company" && !props.liveAvailable}>Send</button>}
        </div>
      </form>
    </div>
  );
}

function CompaniesPane({ companies, templates, onOpen, onDeploy }: {
  companies: CompanySnapshot[];
  templates: CompanyTemplate[];
  onOpen: (id: string) => void;
  onDeploy: (templateId: string, name: string) => Promise<void>;
}) {
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="app-panel">
      <h2>My AI Companies</h2>
      {companies.length === 0 && <p className="app-muted">No company has been created in this workspace.</p>}
      <ul className="app-cards">
        {companies.map((company) => (
          <li key={company.companyId}>
            <button type="button" onClick={() => onOpen(company.companyId)}>
              <strong>{company.name}</strong>
              <span>{company.industry || company.status || "Open workspace"}</span>
            </button>
          </li>
        ))}
      </ul>
      <h2>Explore AI Companies</h2>
      {error && <p className="app-error">{error}</p>}
      <ul className="app-cards">
        {templates.map((template) => (
          <li key={template.templateId}>
            <strong>{template.name}</strong>
            <span>{template.summary}</span>
            <button type="button" disabled={!template.deployable} onClick={() => {
              void onDeploy(template.templateId, template.name).catch((err) => setError(errorText(err)));
            }}>{template.deployable ? "Create AI Company" : template.blockedReason || "Unavailable"}</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function WorkflowsPane({ apiKey }: { apiKey: string }) {
  const [rows, setRows] = useState<Array<{ workflowId: string; name: string; status?: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listWorkflows(apiKey).then(setRows).catch((err) => setError(errorText(err)));
  }, [apiKey]);
  return (
    <div className="app-panel">
      <h2>Workflows</h2>
      {error && <p className="app-error">{error}</p>}
      {rows.length === 0 && !error && <p className="app-muted">No workflows yet.</p>}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.workflowId}>
            <strong>{row.name}</strong>
            <span>{row.status || "saved"}</span>
            <button type="button" onClick={() => void runWorkflow(row.workflowId, apiKey).catch((err) => setError(errorText(err)))}>Run</button>
          </li>
        ))}
      </ul>
    </div>
  );
}

function KnowledgePane({ apiKey }: { apiKey: string }) {
  const [rows, setRows] = useState<Array<{ docId: string; title: string; snippet?: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listKnowledgeDocs(apiKey).then(setRows).catch((err) => setError(errorText(err)));
  }, [apiKey]);
  return (
    <div className="app-panel">
      <h2>Knowledge / Files</h2>
      {error && <p className="app-error">{error}</p>}
      {rows.length === 0 && !error && <p className="app-muted">No knowledge documents yet. Text attachments from chat are stored here when the upload succeeds.</p>}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.docId}>
            <strong>{row.title}</strong>
            <span>{row.snippet || ""}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

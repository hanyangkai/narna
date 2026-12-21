import { FormEvent, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router-dom";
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
  fetchBillingStatus,
  fetchCompany,
  fetchGuestModelCatalog,
  fetchGuestQuota,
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
import { ConnectionsPane } from "./ConnectionsPane";
import { PlanPane } from "./PlanPane";
import "./app.css";

const KEY = "uap_api_key";
const MODEL_KEY = "narna_app_model";
const THEME_KEY = "narna_app_theme";
const SIDEBAR_KEY = "narna_app_sidebar";
const MAX_FILES = 3;
const MAX_FILE_BYTES = 200_000;
const TEXT_EXT = /\.(txt|md|csv|json|ya?ml)$/i;

type Mode = "chat" | "agent" | "company";
type ChatMeta = AgentAskResponse & { mode?: string; companyId?: string; runId?: string; status?: string };
type ChatItem = { role: "user" | "assistant"; text: string; meta?: ChatMeta };
type Skill = { skillId: string; name: string; tags?: string[] };

const STARTERS = [
  "Research this and recommend the next action",
  "Turn this request into a checklist and execute the first step",
  "Find the risk in this plan and what to do about it",
];

function storedKey(): string {
  return localStorage.getItem(KEY) || "";
}

const GUEST_KEY = "narna_guest_id";
const GUEST_THREADS = "narna_guest_threads";

type GuestThread = { id: string; title: string; items: ChatItem[]; updatedAt: number };

function guestId(): string {
  const existing = localStorage.getItem(GUEST_KEY) || "";
  if (/^gst_[A-Za-z0-9_-]{16,80}$/.test(existing)) return existing;
  const next = `gst_${crypto.randomUUID().replace(/-/g, "")}`;
  localStorage.setItem(GUEST_KEY, next);
  return next;
}

function readGuestThreads(): GuestThread[] {
  try {
    const rows = JSON.parse(localStorage.getItem(GUEST_THREADS) || "[]") as GuestThread[];
    return Array.isArray(rows) ? rows : [];
  } catch {
    return [];
  }
}

function writeGuestThreads(rows: GuestThread[]) {
  localStorage.setItem(GUEST_THREADS, JSON.stringify(rows.slice(0, 30)));
}

function saveGuestThread(id: string, title: string, items: ChatItem[]) {
  const rows = readGuestThreads();
  const existing = rows.find((row) => row.id === id);
  writeGuestThreads([
    { id, title: existing?.title || title.slice(0, 80) || "New task", items, updatedAt: Date.now() },
    ...rows.filter((row) => row.id !== id),
  ]);
}

function errorText(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("rate_limited") || raw.includes("Quá nhiều yêu cầu")) {
    return "Too many requests. Wait a moment and try again.";
  }
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown; error?: unknown };
    if (parsed.error === "rate_limited") return "Too many requests. Wait a moment and try again.";
    if (typeof parsed.detail === "string" && parsed.detail.trim()) return parsed.detail;
    if (parsed.detail && typeof parsed.detail === "object" && "message" in parsed.detail && typeof (parsed.detail as { message?: unknown }).message === "string") {
      return (parsed.detail as { message: string }).message;
    }
    if (typeof parsed.error === "string" && parsed.error.trim()) return parsed.error;
  } catch {
    return raw;
  }
  return raw;
}

function readableSkill(markdown: string): string {
  return markdown.replace(/^---[\s\S]*?---\s*/, "").trim();
}

function visibleTags(tags?: string[]): string[] {
  const labels: string[] = [];
  for (const tag of tags || []) {
    if (tag === "agent-template" || tag.startsWith("template:")) continue;
    const label = tag.replace(/[-_]/g, " ");
    if (!labels.includes(label)) labels.push(label);
  }
  return labels;
}

function skillSummary(markdown: string, name = ""): string {
  let text = readableSkill(markdown)
    .replace(/^#+\s*/gm, "")
    .replace(/\s+/g, " ")
    .trim();
  if (name) {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    text = text.replace(new RegExp(`^(?:${escaped}\\s*)+`, "i"), "").trim();
  }
  if (text.length <= 180) return text;
  const cut = text.slice(0, 180);
  const stop = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf(" "));
  return `${(stop > 80 ? cut.slice(0, stop) : cut).trim()}…`;
}

function presentReply(text: string): string {
  return text.replace(/([^\n#])[ \t]*#{1,3}[ \t]+/g, "$1\n\n");
}

const TRIAL_NOTE = "Chưa kết nối mô hình trực tiếp, nên đây là câu trả lời thử.";

function historyPreview(preview?: string): string {
  const text = (preview || "").trim();
  const ended = text.match(/^Workforce run wfrun_[a-z0-9]+ ended with status (\w+)/i);
  if (ended) return `Company run ${ended[1]}`;
  if (/^Workforce run wfrun_/i.test(text)) return "Company run";
  if (text.startsWith("The company accepted the objective")) return "Company accepted the objective";
  return text;
}

function TrialReply({ text }: { text: string }) {
  const source = presentReply(text);
  if (!source.includes(TRIAL_NOTE)) return <AskMarkdown source={source} />;
  const [lead, rest = ""] = source.split(TRIAL_NOTE);
  const body = rest.replace(/^\s*Việc đã nhận:\s*/i, "").trim();
  return (
    <div className="app-trial">
      {lead.trim() ? <AskMarkdown source={lead.trim()} /> : null}
      <p className="app-trial-note">Trial reply. {TRIAL_NOTE}</p>
      {body ? <AskMarkdown source={body} /> : null}
    </div>
  );
}

function NavGlyph({ name }: { name: "companies" | "agents" | "workflows" | "knowledge" | "integrations" | "settings" | "shop" | "signout" }) {
  const paths: Record<typeof name, string> = {
    companies: "M4 20V9l8-5 8 5v11M9 20v-6h6v6",
    agents: "M12 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6ZM6.5 19c.8-2.6 2.9-4 5.5-4s4.7 1.4 5.5 4",
    workflows: "M5 5h6v6H5V5Zm8 8h6v6h-6v-6ZM11 8h3v4",
    knowledge: "M7 4h8l3 3v13H7V4Zm8 0v3h3",
    integrations: "M9 8a3 3 0 0 1 0 6H7a3 3 0 0 1 0-6h2Zm6 2a3 3 0 0 1 0 6h-2a3 3 0 0 1 0-6h2Zm-5 2h4",
    settings: "M12 8.2a3.8 3.8 0 1 0 0 7.6 3.8 3.8 0 0 0 0-7.6ZM12 3.5v2.2M12 18.3v2.2M3.5 12h2.2M18.3 12h2.2M6 6l1.6 1.6M16.4 16.4 18 18M18 6l-1.6 1.6M7.6 16.4 6 18",
    shop: "M6 9h12l-1 10H7L6 9Zm2.2 0V7.5a3.8 3.8 0 0 1 7.6 0V9",
    signout: "M9 5H6v14h3M11 12h8m-3-3 3 3-3 3",
  };
  return (
    <svg className="app-nav-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={paths[name]} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

function AssistantBody({ text }: { text: string }) {
  const blocks = presentReply(text).split(/\n{2,}/).map((block) => block.trim()).filter(Boolean);
  const roleLine = /^([A-Z][A-Za-z0-9 /-]{1,48}):\s+([\s\S]+)$/;
  const structured = blocks.length > 1 && blocks.some((block) => roleLine.test(block));
  if (!structured) return <TrialReply text={text} />;
  return (
    <div className="app-reply-stack">
      {blocks.map((block, index) => {
        const match = block.match(roleLine);
        if (!match) return <TrialReply key={index} text={block} />;
        return (
          <section key={index} className="app-reply-block">
            <h3>{match[1]}</h3>
            <TrialReply text={match[2]} />
          </section>
        );
      })}
    </div>
  );
}

function connectHref(path?: string): string {
  if (!path || path === "/app/connections") return "/connections";
  return path.replace(/^\/app(?=\/|$)/, "") || "/connections";
}

function routeMode(pathname: string): "chat" | "agents" | "agent" | "companies" | "company" | "workflows" | "knowledge" | "integrations" | "connections" | "settings" {
  if (pathname.startsWith("/agents/")) return "agent";
  if (pathname.startsWith("/agents")) return "agents";
  if (pathname.startsWith("/companies/")) return "company";
  if (pathname.startsWith("/companies")) return "companies";
  if (pathname.startsWith("/workflows")) return "workflows";
  if (pathname.startsWith("/knowledge")) return "knowledge";
  if (pathname.startsWith("/connections") || pathname.startsWith("/integrations")) return "connections";
  if (pathname.startsWith("/settings")) return "settings";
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
  const [planName, setPlanName] = useState("free");
  const [guestRemaining, setGuestRemaining] = useState<number | null>(null);
  const [loginOpen, setLoginOpen] = useState(false);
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
  const [dialog, setDialog] = useState<{ kind: "rename" | "delete"; sessionId: string; title: string } | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [skillMarkdown, setSkillMarkdown] = useState("");
  const [artifacts, setArtifacts] = useState<Array<{ artifactId: string; title: string }>>([]);
  const [memories, setMemories] = useState<Array<{ memoryId: string; text: string }>>([]);
  const [activeSessionId, setActiveSessionId] = useState(conversationId || "");
  const recoveredRuns = useRef(new Set<string>());
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef<string>("");
  const logRef = useRef<HTMLDivElement>(null);

  const selectedModel = models.find((model) => model.id === modelId) || models[0];
  const selectedSkill = skills.find((skill) => skill.skillId === (agentId || skillId));
  const selectedCompany = companies.find((company) => company.companyId === (companyId || companyChoice));
  const openSession = sessions.find((session) => session.sessionId === conversationId);

  useEffect(() => {
    document.documentElement.dataset.appTheme = theme;
    localStorage.setItem(THEME_KEY, theme);
  }, [theme]);

  const refreshSessions = (search = query) => {
    if (!apiKey) {
      const rows = readGuestThreads().filter((thread) => !search || thread.title.toLowerCase().includes(search.toLowerCase()));
      setSessions(rows.map((thread) => ({ sessionId: thread.id, title: thread.title, preview: thread.items[thread.items.length - 1]?.text || "", channel: "guest" })));
      return;
    }
    listAgentSessions(apiKey, search || undefined)
      .then((rows) => setSessions(rows.filter((session) => session.channel !== "company-ceo")))
      .catch((err) => setError(errorText(err)));
  };

  useEffect(() => {
    if (!apiKey) {
      refreshSessions();
      fetchGuestModelCatalog()
        .then((catalog) => {
          setModels(catalog.models);
          setLiveAvailable(catalog.liveAvailable);
          const next = catalog.models[0];
          if (next) setModelId(next.id);
        })
        .catch((err) => setError(errorText(err)));
      fetchGuestQuota(guestId()).then((quota) => setGuestRemaining(quota.remaining)).catch(() => setGuestRemaining(null));
      return;
    }
    refreshSessions();
    listAgentSkills(apiKey).then(setSkills).catch((err) => { setSkills([]); setError(errorText(err)); });
    listCompanies(apiKey).then((rows) => {
      setCompanies(rows);
      if (rows[0] && !companyChoice) setCompanyChoice(rows[0].companyId);
    }).catch((err) => { setCompanies([]); setError(errorText(err)); });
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
    fetchBillingStatus(apiKey).then((status) => setPlanName(status.plan || "free")).catch(() => setPlanName("free"));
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
    const sessionId = conversationId || activeSessionId || "";
    if (!sessionId) {
      setItems([]);
      return;
    }
    if (!apiKey) {
      const thread = readGuestThreads().find((row) => row.id === sessionId);
      setItems(thread?.items || []);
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
            meta: message.meta as ChatMeta | undefined,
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
    const sessionId = conversationId || "";
    const last = items[items.length - 1];
    const runId = last?.meta?.runId;
    if (!apiKey || !sessionId || busy || loadingSession || last?.role !== "assistant" || !runId || last.meta?.status) return;
    if (recoveredRuns.current.has(runId) || items.some((item) => item.text.includes(`Workforce run ${runId} ended with status`))) return;
    recoveredRuns.current.add(runId);
    let cancelled = false;
    void (async () => {
      try {
        const run = await pollRun(runId);
        if (cancelled || !run) return;
        const summary = companySummary(runId, run);
        setItems((prev) => prev.some((item) => item.text === summary) ? prev : [...prev, { role: "assistant", text: summary, meta: { ...last.meta, answer: summary, dqs: null, guardian: null, decisionId: "", sessionId, modelsUsed: [], sources: [], status: run.status } }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: last.meta?.companyId, runId, status: run.status } }, apiKey);
        refreshSessions();
      } catch (err) {
        if (!cancelled) setError(errorText(err));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [apiKey, conversationId, items, busy, loadingSession]);

  useEffect(() => {
    if (!apiKey || !contextOpen) return;
    listArtifacts(apiKey).then(setArtifacts).catch(() => setArtifacts([]));
    listScopedMemory(apiKey).then((rows) => setMemories(rows.slice(0, 8))).catch(() => setMemories([]));
  }, [apiKey, contextOpen]);

  useEffect(() => {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [items, streamText, status]);

  useEffect(() => {
    if (!menuId && !dialog) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setMenuId(null);
      setDialog(null);
    };
    const onPointer = () => setMenuId(null);
    window.addEventListener("keydown", onKey);
    window.addEventListener("click", onPointer);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("click", onPointer);
    };
  }, [menuId, dialog]);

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
    if (apiKey && turnRef.current) void cancelAskTurn(turnRef.current, apiKey).catch(() => undefined);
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
        if (apiKey) await uploadKnowledgeFile({ filename: file.name, text, visibility: "private" }, apiKey).catch(() => undefined);
      }
      setFiles((prev) => [...prev, ...next]);
      setError(null);
    } catch (err) {
      setError(errorText(err));
    }
  };

  const runAsk = async (message: string, skill?: string) => {
    if (!liveAvailable || !selectedModel) {
      setError(apiKey ? "No live model is configured for this account." : "No live model is configured for guest chat.");
      return;
    }
    if (!apiKey && guestRemaining === 0) {
      setError("Free guest limit reached. Sign in to keep using the agent.");
      setLoginOpen(true);
      return;
    }
    setBusy(true);
    setError(null);
    setLastUser(message);
    setItems((prev) => [...prev, { role: "user", text: message }]);
    setInput("");
    setStreamText("");
    setStatus("Reading the task");
    const controller = new AbortController();
    abortRef.current = controller;
    turnRef.current = "";
    const sessionId = activeSessionId || conversationId || "";
    try {
      const response = await askNarna(message, {
        apiKey: apiKey || undefined,
        guestId: apiKey ? undefined : guestId(),
        sessionId: sessionId || undefined,
        files,
        skillId: apiKey ? skill || undefined : undefined,
        llmProvider: selectedModel.provider,
        llmModel: selectedModel.model || undefined,
        signal: controller.signal,
        onStatus: (phase) => setStatus(phase === "reason" ? "Working with tools and workspace context" : "Reading the task"),
        onTurn: (turnId) => {
          turnRef.current = turnId;
        },
        onToken: (text) => setStreamText((prev) => prev + text),
      });
      setFiles([]);
      setStreamText("");
      const nextSessionId = response.sessionId || sessionId || `guest_${crypto.randomUUID().replace(/-/g, "")}`;
      setItems((prev) => {
        const next = [...prev, { role: "assistant" as const, text: response.answer, meta: response }];
        if (!apiKey) saveGuestThread(nextSessionId, prev.find((item) => item.role === "user")?.text || message, next);
        return next;
      });
      if (!apiKey && typeof response.guest?.remaining === "number") setGuestRemaining(response.guest.remaining);
      refreshSessions();
      setActiveSessionId(nextSessionId);
      if (nextSessionId !== conversationId) navigate(`/chat/${nextSessionId}`);
    } catch (err) {
      if (!(controller.signal.aborted || (err instanceof DOMException && err.name === "AbortError"))) {
        const text = errorText(err);
        setError(text);
        if (!apiKey && text.includes("Sign in")) {
          setGuestRemaining(0);
          setLoginOpen(true);
        }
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

  const companySummary = (runId: string, run: Awaited<ReturnType<typeof fetchWorkforce>> | null) => {
    const lines = (run?.outputs || []).map((row) => `${row.title || row.role || "Agent"}: ${row.answer || ""}`.trim());
    const trial = lines.some((line) => line.includes("Chưa kết nối mô hình trực tiếp"));
    return run
      ? [
          `Workforce run ${runId} ended with status ${run.status}.`,
          trial ? "No live model was configured, so the runtime returned trial replies." : "",
          ...lines,
        ].filter(Boolean).join("\n\n")
      : `Workforce run ${runId} is still running.`;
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
        const summary = companySummary(runId, run);
        setItems((prev) => [...prev, { role: "assistant", text: summary }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: company.companyId, runId, status: run?.status } }, apiKey);
      }
      refreshSessions();
      setActiveSessionId(sessionId);
      if (sessionId !== conversationId) navigate(`/chat/${sessionId}`);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const submit = () => {
    const message = input.trim();
    if (!message || busy) return;
    if (!apiKey && mode !== "chat") {
      setLoginOpen(true);
      return;
    }
    if (mode === "agent") {
      void runAsk(message, agentId || skillId || undefined);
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
    if (!apiKey) {
      if (!previous) return;
      const userIndex = items.slice(0, index).map((item) => item.role).lastIndexOf("user");
      setItems((prev) => prev.slice(0, Math.max(0, userIndex)));
      await runAsk(previous.text);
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

  const needsAccount = !apiKey && page !== "chat" && page !== "settings";
  const openAccount = () => setLoginOpen(true);

  return (
    <div className={`narna-app ${collapsed ? "is-collapsed" : ""} ${drawer ? "drawer-open" : ""}`} data-theme={theme}>
      <aside className="app-sidebar">
        <div className="app-brand">
          <button type="button" className="app-icon" onClick={() => { setCollapsed((value) => { localStorage.setItem(SIDEBAR_KEY, value ? "0" : "1"); return !value; }); }} aria-label="Toggle sidebar">☰</button>
          <Link to="/" className="app-wordmark">NARNA</Link>
        </div>
        <button type="button" className="app-new" onClick={() => { setItems([]); setFiles([]); setActiveSessionId(""); setMode("chat"); navigate("/"); setDrawer(false); }} aria-label="New task"><span className="app-new-short">+</span><span className="app-new-label">New task</span></button>
        <label className="app-search">
          <span className="sr-only">Search conversations</span>
          <input value={query} onChange={(event) => { setQuery(event.target.value); refreshSessions(event.target.value); }} placeholder="Search conversations" />
        </label>
        <nav className="app-history" aria-label="Recent conversations">
          {filteredSessions.length === 0 && <p className="app-muted">No conversations yet.</p>}
          {filteredSessions.map((session) => (
            <div key={session.sessionId} className={`app-history-row ${conversationId === session.sessionId ? "active" : ""}`}>
              <button type="button" onClick={() => { navigate(`/chat/${session.sessionId}`); setDrawer(false); }}>
                <strong>{session.title || "Untitled"}</strong>
                <span>{historyPreview(session.preview)}</span>
              </button>
              <button type="button" className="app-more" aria-label="Conversation actions" aria-expanded={menuId === session.sessionId} onClick={(event) => { event.stopPropagation(); setMenuId(menuId === session.sessionId ? null : session.sessionId); }}>•••</button>
              {menuId === session.sessionId && apiKey && (
                <div className="app-menu" onClick={(event) => event.stopPropagation()}>
                  <button type="button" onClick={() => {
                    setRenameValue(session.title || "");
                    setDialog({ kind: "rename", sessionId: session.sessionId, title: session.title || "" });
                    setMenuId(null);
                  }}>Rename</button>
                  <button type="button" onClick={() => {
                    setDialog({ kind: "delete", sessionId: session.sessionId, title: session.title || "this conversation" });
                    setMenuId(null);
                  }}>Delete</button>
                </div>
              )}
              {menuId === session.sessionId && !apiKey && (
                <div className="app-menu" onClick={(event) => event.stopPropagation()}>
                  <button type="button" onClick={() => {
                    writeGuestThreads(readGuestThreads().filter((row) => row.id !== session.sessionId));
                    refreshSessions();
                    if (conversationId === session.sessionId) {
                      setActiveSessionId("");
                      setItems([]);
                      navigate("/");
                    }
                    setMenuId(null);
                  }}>Delete</button>
                </div>
              )}
            </div>
          ))}
        </nav>
        <nav className="app-links" aria-label="Workspace">
          <NavLink to="/companies" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} title="AI Companies" aria-label="AI Companies"><NavGlyph name="companies" /><span className="app-nav-label">AI Companies</span></NavLink>
          <NavLink to="/agents" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} title="Agents" aria-label="Agents"><NavGlyph name="agents" /><span className="app-nav-label">Agents</span></NavLink>
          <NavLink to="/workflows" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} title="Workflows" aria-label="Workflows"><NavGlyph name="workflows" /><span className="app-nav-label">Workflows</span></NavLink>
          <NavLink to="/knowledge" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} title="Knowledge" aria-label="Knowledge"><NavGlyph name="knowledge" /><span className="app-nav-label">Knowledge</span></NavLink>
          <NavLink to="/connections" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} title="Connections" aria-label="Connections"><NavGlyph name="integrations" /><span className="app-nav-label">Connections</span></NavLink>
          <NavLink to="/settings" onClick={() => setDrawer(false)} title="Settings" aria-label="Settings"><NavGlyph name="settings" /><span className="app-nav-label">Settings</span></NavLink>
          <Link to="/shop" title="Shop workspace" aria-label="Shop workspace"><NavGlyph name="shop" /><span className="app-nav-label">Shop workspace</span></Link>
        </nav>
        <div className="app-account">
          {apiKey ? (
            <>
              <span>{planName === "cloud" || planName === "pro" ? "Pro" : planName === "team" ? "Team" : planName === "business" ? "Business" : "Free"} · {apiKey.slice(0, 8)}…</span>
              <button type="button" aria-label="Sign out" title="Sign out" onClick={() => { localStorage.removeItem(KEY); setApiKey(""); setPlanName("free"); setItems([]); setActiveSessionId(""); navigate("/"); }}><NavGlyph name="signout" /><span className="app-nav-label">Sign out</span></button>
            </>
          ) : (
            <>
              <span>{guestRemaining == null ? "Guest" : `${guestRemaining} free turns left`}</span>
              <button type="button" className="app-signin-btn" aria-label="Sign in" onClick={openAccount}>Sign in</button>
            </>
          )}
        </div>
      </aside>
      {drawer && <button type="button" className="app-backdrop" aria-label="Close navigation" onClick={() => setDrawer(false)} />}

      <section className="app-main">
        <header className="app-top">
          <button type="button" className="app-icon app-drawer-btn" onClick={() => setDrawer((value) => !value)} aria-label="Open navigation">☰</button>
          <div>
            <p className="app-kicker">NARNA</p>
            <h1>{page === "chat" ? (conversationId ? (openSession?.title || "Task") : "New task") : page === "agent" ? (selectedSkill?.name || "Agent") : page === "agents" ? "Agents" : page === "company" ? (selectedCompany?.name || "AI Company") : page === "companies" ? "AI Companies" : page === "workflows" ? "Workflows" : page === "knowledge" ? "Knowledge" : page === "connections" || page === "integrations" ? "Connections" : page === "settings" ? "Settings" : page}</h1>
          </div>
          <button type="button" className="app-context-btn" onClick={() => { if (!apiKey) { openAccount(); return; } setMenuId(null); setContextOpen((value) => !value); }}>{contextOpen ? "Hide context" : "Context"}</button>
        </header>

        {error && <div className="app-error" role="alert"><span>{error}</span>{lastUser ? <button type="button" onClick={() => mode === "company" ? void runCompany(lastUser) : void runAsk(lastUser, mode === "agent" ? skillId : undefined)}>Retry</button> : null}</div>}
        {!apiKey && page === "chat" && (
          <div className="app-guest-limit">
            <p>{guestRemaining === 0 ? "Free guest limit reached. Sign in to keep using the agent." : guestRemaining == null ? "Chat with the agent for free. Sign in to keep history and raise the limit." : `${guestRemaining} free turns left in this 24-hour window.`}</p>
            <button type="button" onClick={openAccount}>Sign in</button>
          </div>
        )}

        {needsAccount ? (
          <div className="app-panel"><div className="app-panel-inner">
            <div className="app-settings-card">
              <p><strong>Sign in required</strong></p>
              <p className="app-muted">Guest chat is open. Workspace pages stay on the signed-in account.</p>
              <button type="button" className="app-signin-btn" onClick={openAccount}>Sign in</button>
            </div>
          </div></div>
        ) : null}

        {!needsAccount && (page === "chat" || page === "agent" || page === "company") ? (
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
            setMode={(next) => { if (!apiKey && next !== "chat") { openAccount(); return; } setMode(next); }}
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
            guestLocked={!apiKey && guestRemaining === 0}
          />
        ) : null}

        {apiKey && page === "agents" && (
          <div className="app-panel"><div className="app-panel-inner">
            {skills.length === 0 && <p className="app-muted">No agents are installed in this workspace.</p>}
            <ul className="app-cards">
              {skills.map((skill) => (
                <li key={skill.skillId}>
                  <Link to={`/agents/${skill.skillId}`} className="app-agent-row">
                    <strong>{skill.name}</strong>
                    <span className="app-badge">{visibleTags(skill.tags).join(" · ") || "Workspace agent"}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </div></div>
        )}

        {apiKey && page === "companies" && (
          <CompaniesPane
            companies={companies}
            templates={templates}
            onOpen={(id) => navigate(`/companies/${id}`)}
            onDeploy={async (templateId, name) => {
              const company = await deployCompany({ templateId, name }, apiKey);
              setCompanies((prev) => [company, ...prev]);
              navigate(`/companies/${company.companyId}`);
            }}
          />
        )}

        {apiKey && page === "workflows" && <WorkflowsPane apiKey={apiKey} />}
        {apiKey && page === "knowledge" && <KnowledgePane apiKey={apiKey} />}
        {apiKey && (page === "connections" || page === "integrations") && <ConnectionsPane apiKey={apiKey} skills={skills} />}
        {page === "settings" && (
          <div className="app-panel"><div className="app-panel-inner">
            {apiKey ? <PlanPane apiKey={apiKey} onPlan={setPlanName} /> : (
              <div className="app-settings-card">
                <p><strong>Plans</strong></p>
                <p className="app-muted">Sign in to upgrade this account. Payment stays inside Settings after you sign in.</p>
                <button type="button" className="app-signin-btn" onClick={openAccount}>Sign in to upgrade</button>
              </div>
            )}
            <div className="app-settings-card">
              <label className="app-setting">
                Theme
                <select value={theme} onChange={(event) => setTheme(event.target.value === "dark" ? "dark" : "light")}>
                  <option value="light">Light</option>
                  <option value="dark">Dark</option>
                </select>
              </label>
              {apiKey && <p><Link to="/settings/models">Model provider settings</Link></p>}
              {apiKey && <p className="app-muted">Provider keys stay on the server or in the existing model settings. This page does not display secret values.</p>}
              <p><Link to="/terms">Terms</Link> · <Link to="/privacy">Privacy</Link></p>
            </div>
          </div></div>
        )}
      </section>

      {contextOpen && (
        <aside className="app-context">
          <h2>Context</h2>
          <p><strong>Mode</strong> {mode === "company" ? "AI Company" : "Agent"}</p>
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
      {loginOpen && (
        <div className="app-login-overlay">
          <LoginScreen
            theme={theme}
            onCancel={() => setLoginOpen(false)}
            onReady={(key) => { localStorage.setItem(KEY, key); setApiKey(key); setLoginOpen(false); setGuestRemaining(null); setItems([]); setActiveSessionId(""); navigate("/"); }}
          />
        </div>
      )}
      {dialog && (
        <div className="app-dialog-backdrop" role="presentation" onClick={() => setDialog(null)}>
          <div className="app-dialog" role="dialog" aria-modal="true" aria-labelledby="app-dialog-title" onClick={(event) => event.stopPropagation()}>
            <h2 id="app-dialog-title">{dialog.kind === "rename" ? "Rename conversation" : "Delete conversation"}</h2>
            {dialog.kind === "rename" ? (
              <input value={renameValue} onChange={(event) => setRenameValue(event.target.value)} aria-label="Conversation title" />
            ) : (
              <p>Delete “{dialog.title}”? This cannot be undone.</p>
            )}
            <div className="app-dialog-actions">
              <button type="button" onClick={() => setDialog(null)}>Cancel</button>
              <button type="button" className="app-primary" onClick={() => {
                if (dialog.kind === "rename") {
                  const title = renameValue.trim();
                  if (!title) return;
                  void renameAgentSession(dialog.sessionId, title, apiKey).then(() => refreshSessions()).catch((err) => setError(errorText(err)));
                } else {
                  void deleteAgentSession(dialog.sessionId, apiKey).then(() => {
                    refreshSessions();
                    if (conversationId === dialog.sessionId) navigate("/");
                  }).catch((err) => setError(errorText(err)));
                }
                setDialog(null);
              }}>{dialog.kind === "rename" ? "Save" : "Delete"}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function LoginScreen({ onReady, onCancel, theme }: { onReady: (key: string) => void; onCancel?: () => void; theme: string }) {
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
        <h1>Sign in to NARNA</h1>
        <p className="app-muted">Give the agent a task. It can use workspace tools and connected apps.</p>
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
        {onCancel && <button type="button" onClick={onCancel}>Continue as guest</button>}
        <p className="app-muted"><Link to="/settings">Plans</Link> · <Link to="/terms">Terms</Link> · <Link to="/privacy">Privacy</Link></p>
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
  guestLocked?: boolean;
}) {
  const empty = props.items.length === 0 && !props.streamText && !props.loading;
  const [toolsOpen, setToolsOpen] = useState(false);
  const modeLabel = props.mode === "company" ? "AI Company" : "Agent";
  const targetLabel = props.mode === "company"
    ? (props.selectedCompany?.name || "Select a company")
    : props.mode === "agent"
      ? (props.selectedSkill?.name || "NARNA agent")
      : (props.liveAvailable ? "Uses tools and connected apps" : "No live model");
  return (
    <div className="app-chat">
      <div className="app-log" ref={props.logRef}>
        {props.loading && <p className="app-muted">Loading conversation…</p>}
        {empty && (
          <div className="app-welcome">
            <p className="app-kicker">NARNA</p>
            <h2>{props.page === "agent" && props.selectedSkill ? `Assign work to ${props.selectedSkill.name}` : props.page === "company" && props.selectedCompany ? `Delegate to ${props.selectedCompany.name}` : "What should the agent do?"}</h2>
            <p>{props.page === "agent" ? "The task runs through the agent runtime with this agent." : props.page === "company" ? "The company records the objective and reports only the workforce states it returns." : "Assign a task. NARNA plans, uses workspace tools, and acts through connected apps when they are available."}</p>
            {props.page === "chat" && (
              <div className="app-starters">
                {props.starters.map((starter) => (
                  <button key={starter} type="button" onClick={() => props.setInput(starter)}>{starter}</button>
                ))}
              </div>
            )}
          </div>
        )}
        {props.items.map((item, index) => (
          <article key={`${item.role}-${index}`} className={`app-msg ${item.role}`}>
            <p className="app-msg-role">{item.role === "user" ? "You" : "NARNA"}</p>
            <div className="app-msg-body">{item.role === "assistant" ? <AssistantBody text={item.text} /> : <AskMarkdown source={item.text} />}</div>
            {item.role === "assistant" && item.meta?.toolsUsed?.length ? (
              <div className="app-tool-results">
                {item.meta.toolsUsed.map((tool, toolIndex) => {
                  const result = tool.result && typeof tool.result === "object" ? tool.result as { ok?: boolean; error?: string; code?: string; connectPath?: string; accountLabel?: string } : null;
                  return (
                    <p key={`${tool.tool}-${toolIndex}`} className="app-muted">
                      {tool.tool}
                      {result?.accountLabel ? ` · ${result.accountLabel}` : ""}
                      {result?.ok === false ? ` · ${result.error || "failed"}` : " · done"}
                      {result?.code === "not_connected" ? <> · <Link to={connectHref(result.connectPath)}>Connect</Link></> : null}
                    </p>
                  );
                })}
              </div>
            ) : null}
            {item.role === "assistant" && (
              <div className="app-msg-actions">
                <button type="button" onClick={() => props.onCopy(item.text)}>Copy</button>
                <button type="button" onClick={() => props.onRegenerate(index)}>Regenerate</button>
              </div>
            )}
          </article>
        ))}
        {props.streamText && <article className="app-msg assistant"><p className="app-msg-role">NARNA</p><div className="app-msg-body"><AskMarkdown source={presentReply(props.streamText)} /></div></article>}
        {props.status && <p className="app-status">{props.status}</p>}
      </div>
      <form className="app-composer" onSubmit={(event) => { event.preventDefault(); props.onSubmit(); }}>
        <div className={`app-composer-box ${toolsOpen ? "tools-open" : ""}`}>
        <button type="button" className="app-tools-toggle" aria-expanded={toolsOpen} onClick={() => setToolsOpen((value) => !value)}>
          <span>{modeLabel} · {targetLabel}</span>
          <span className="app-tools-action">{toolsOpen ? "Hide" : "Change"}</span>
        </button>
        <div className="app-composer-tools">
          <select value={props.mode} onChange={(event) => props.setMode(event.target.value as Mode)} aria-label="Execution mode">
            <option value="chat">Agent</option>
            <option value="agent">Named agent</option>
            <option value="company">AI Company</option>
          </select>
          <select value={props.modelId} onChange={(event) => props.setModelId(event.target.value)} aria-label="Model" disabled={!props.liveAvailable}>
            {!props.liveAvailable && <option value="">No live model configured</option>}
            {props.models.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
          </select>
          {props.mode === "agent" && (
            <select value={props.skillId} onChange={(event) => props.setSkillId(event.target.value)} aria-label="Agent">
              <option value="">NARNA agent</option>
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
            <p className="app-muted">{visibleTags(props.selectedSkill.tags).join(" · ") || "Workspace agent"}</p>
            {props.skillMarkdown && <p>{skillSummary(props.skillMarkdown, props.selectedSkill.name)}</p>}
          </div>
        )}
        {props.selectedCompany && props.mode === "company" && (
          <p className="app-muted">Delegating to {props.selectedCompany.name}. Progress shows only states returned by the company runtime.</p>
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
          onChange={(event) => {
            props.setInput(event.target.value);
            event.currentTarget.style.height = "auto";
            event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 160)}px`;
          }}
          placeholder={props.mode === "company" || props.liveAvailable ? "Assign a task to the agent" : "No live model is configured"}
          rows={1}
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
          {props.busy ? <button type="button" className="app-send" onClick={props.onStop}>Stop</button> : <button type="submit" className="app-send" disabled={props.guestLocked || (props.mode !== "company" && !props.liveAvailable)}>Send</button>}
        </div>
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
    <div className="app-panel"><div className="app-panel-inner">
      <h2>My AI Companies</h2>
      {companies.length === 0 && <p className="app-muted">No company has been created in this workspace.</p>}
      <ul className="app-cards">
        {companies.map((company) => (
          <li key={company.companyId}>
            <button type="button" className="app-card-open" onClick={() => onOpen(company.companyId)}>
              <strong>{company.name}</strong>
              <span>{company.industry ? company.industry.replace(/\b\w/g, (letter) => letter.toUpperCase()) : company.status || "Open workspace"}</span>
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
            <button type="button" className="app-card-action" disabled={!template.deployable} onClick={() => {
              void onDeploy(template.templateId, template.name).catch((err) => setError(errorText(err)));
            }}>{template.deployable ? "Create AI Company" : template.blockedReason || "Unavailable"}</button>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

function WorkflowsPane({ apiKey }: { apiKey: string }) {
  const [rows, setRows] = useState<Array<{ workflowId: string; name: string; status?: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listWorkflows(apiKey).then(setRows).catch((err) => {
      setError(errorText(err));
    });
  }, [apiKey]);
  return (
    <div className="app-panel"><div className="app-panel-inner">
      {error && <p className="app-error">{error}</p>}
      {rows.length === 0 && !error && (
        <div className="app-empty-panel">
          <h2>No workflows yet</h2>
          <p className="app-muted">Saved workflows appear here and can be run from this page.</p>
        </div>
      )}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.workflowId}>
            <strong>{row.name}</strong>
            <span>{row.status || "saved"}</span>
            <button type="button" className="app-card-action" onClick={() => void runWorkflow(row.workflowId, apiKey).catch((err) => setError(errorText(err)))}>Run</button>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

function KnowledgePane({ apiKey }: { apiKey: string }) {
  const [rows, setRows] = useState<Array<{ docId: string; title: string; snippet?: string }>>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    listKnowledgeDocs(apiKey).then(setRows).catch((err) => {
      setError(errorText(err));
    });
  }, [apiKey]);
  return (
    <div className="app-panel"><div className="app-panel-inner">
      {error && <p className="app-error">{error}</p>}
      {rows.length === 0 && !error && (
        <div className="app-empty-panel">
          <h2>No files yet</h2>
          <p className="app-muted">Text attachments from chat are stored here when the upload succeeds.</p>
        </div>
      )}
      {rows.length > 0 && <h2>Files</h2>}
      <ul className="app-cards">
        {rows.map((row) => (
          <li key={row.docId}>
            <strong>{row.title}</strong>
            <span>{row.snippet || ""}</span>
          </li>
        ))}
      </ul>
    </div></div>
  );
}

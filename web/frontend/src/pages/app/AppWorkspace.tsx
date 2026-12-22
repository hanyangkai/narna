import { FormEvent, useCallback, useEffect, useMemo, useRef, useState, type RefObject } from "react";
import { Link, NavLink, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  appendAgentSessionMessage,
  askNarna,
  cancelAskTurn,
  createAgentSession,
  createCompanyObjective,
  delegateCompanyObjective,
  deleteAgentSession,
  fetchAgentModelCatalog,
  fetchAgentSkillMarkdown,
  fetchBillingStatus,
  fetchCompany,
  fetchGuestModelCatalog,
  fetchGuestQuota,
  ensureCompany,
  getAgentSession,
  listAgentSessions,
  listAgentSkills,
  listArtifacts,
  listCompanies,
  listCompanyTemplates,
  listScopedMemory,
  loginWithPassword,
  regenerateAgentSession,
  renameAgentSession,
  signupAccount,
  uploadKnowledgeFile,
  type AgentAskResponse,
  type AgentModelChoice,
  type AgentSessionSummary,
  type CompanySnapshot,
  type CompanyTemplate,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import SocialLoginButtons from "../../components/SocialLoginButtons";
import { ConnectionsPane } from "./ConnectionsPane";
import { PlanPane } from "./PlanPane";
import { AgentProfile, AgentsPane, KnowledgePane, WorkflowsPane } from "./ModulePanes";
import { COMPANY_SECTIONS, CompanyCommand, CompanyDirectory, type CompanySection } from "./CompanyCenter";
import ShopApp from "../shop/ShopApp";
import { API_BASE, SHOP_STORAGE } from "../shop/shopApi";
import "./app.css";

const KEY = "uap_api_key";
const MODEL_KEY = "narna_app_model";
const THEME_KEY = "narna_app_theme";
const SIDEBAR_KEY = "narna_app_sidebar";

function readStoredTheme(): "light" | "dark" {
  const stored = localStorage.getItem(THEME_KEY);
  if (stored === "dark" || stored === "light") return stored;
  if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) return "dark";
  return "light";
}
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

function NavGlyph({ name }: { name: "chat" | "companies" | "agents" | "workflows" | "knowledge" | "integrations" | "settings" | "shop" | "signout" }) {
  const paths: Record<typeof name, string> = {
    chat: "M5 6h14v9H9l-4 3V6Z",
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

function routeMode(pathname: string): "chat" | "agents" | "agent" | "companies" | "company" | "workflows" | "knowledge" | "integrations" | "connections" | "settings" | "social" {
  if (pathname.startsWith("/social-business") || pathname.startsWith("/app/social-business")) return "social";
  if (pathname.startsWith("/agents/") || pathname.startsWith("/app/agents/")) return "agent";
  if (pathname.startsWith("/agents") || pathname.startsWith("/app/agents")) return "agents";
  if (pathname.startsWith("/companies/") || pathname.startsWith("/app/companies/")) return "company";
  if (pathname.startsWith("/companies") || pathname.startsWith("/app/companies")) return "companies";
  if (pathname.startsWith("/workflows") || pathname.startsWith("/app/workflows")) return "workflows";
  if (pathname.startsWith("/knowledge") || pathname.startsWith("/app/knowledge")) return "knowledge";
  if (pathname.startsWith("/connections") || pathname.startsWith("/integrations") || pathname.startsWith("/admin/integrations") || pathname.startsWith("/app/connections") || pathname.startsWith("/app/integrations") || pathname.startsWith("/app/admin/integrations")) return "connections";
  if (pathname.startsWith("/settings") || pathname.startsWith("/app/settings")) return "settings";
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
  const companySection = (COMPANY_SECTIONS.some(([id]) => id === params.section) ? params.section : "overview") as CompanySection;

  const [apiKey, setApiKey] = useState(storedKey);
  const [theme, setTheme] = useState<"light" | "dark">(readStoredTheme);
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
  const [catalogStatus, setCatalogStatus] = useState<"loading" | "ready" | "error">("loading");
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
    document.documentElement.style.colorScheme = theme;
    localStorage.setItem(THEME_KEY, theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme === "dark" ? "#000000" : "#fafafa");
  }, [theme]);

  const toggleTheme = () => setTheme((value) => (value === "dark" ? "light" : "dark"));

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
      setCatalogStatus("loading");
      fetchGuestModelCatalog()
        .then((catalog) => {
          setModels(catalog.models);
          setLiveAvailable(catalog.liveAvailable);
          setCatalogStatus("ready");
          const next = catalog.models[0];
          if (next) setModelId(next.id);
        })
        .catch((err) => {
          setLiveAvailable(false);
          setCatalogStatus("error");
          setError(errorText(err));
        });
      fetchGuestQuota(guestId()).then((quota) => setGuestRemaining(quota.remaining)).catch(() => setGuestRemaining(null));
      return;
    }
    refreshSessions();
    listAgentSkills(apiKey).then(setSkills).catch((err) => { setSkills([]); setError(errorText(err)); });
    ensureCompany(apiKey).then((company) => {
      setCompanies([company]);
      if (!companyChoice) setCompanyChoice(company.companyId);
      return listCompanies(apiKey);
    }).then((rows) => {
      setCompanies(rows);
      const preferred = rows.find((row) => row.default) || rows[0];
      if (preferred && !companyChoice) setCompanyChoice(preferred.companyId);
    }).catch((err) => { setCompanies([]); setError(errorText(err)); });
    listCompanyTemplates().then(setTemplates).catch(() => setTemplates([]));
    setCatalogStatus("loading");
    setLiveAvailable(false);
    const loadCatalog = (attempt: number) => {
      fetchAgentModelCatalog(apiKey)
        .then((catalog) => {
          setModels(catalog.models);
          setLiveAvailable(catalog.liveAvailable);
          setCatalogStatus("ready");
          setError((current) => (current === "No live model is configured for this account." ? null : current));
          const saved = localStorage.getItem(MODEL_KEY) || "";
          const next = catalog.models.find((model) => model.id === saved) || catalog.models[0];
          if (next) {
            setModelId(next.id);
            localStorage.setItem(MODEL_KEY, next.id);
          }
        })
        .catch((err) => {
          if (attempt < 1) {
            loadCatalog(attempt + 1);
            return;
          }
          setModels([]);
          setLiveAvailable(false);
          setCatalogStatus("error");
          setError(errorText(err));
        });
    };
    loadCatalog(0);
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
    const companyKey = last?.meta?.companyId;
    if (!apiKey || !sessionId || busy || loadingSession || last?.role !== "assistant" || !companyKey || last.meta?.status) return;
    if (recoveredRuns.current.has(sessionId) || items.some((item) => item.text.includes("Company execution ended with status"))) return;
    recoveredRuns.current.add(sessionId);
    let cancelled = false;
    void (async () => {
      try {
        const latest = await pollCompany(companyKey);
        if (cancelled) return;
        const summary = companySummary(latest);
        const status = latest.delegations?.[0]?.status;
        setItems((prev) => prev.some((item) => item.text === summary) ? prev : [...prev, { role: "assistant", text: summary, meta: { ...last.meta, answer: summary, dqs: null, guardian: null, decisionId: "", sessionId, modelsUsed: [], sources: [], status } }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: companyKey, status } }, apiKey);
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

  useEffect(() => {
    if (!apiKey || !companyId) return;
    let cancelled = false;
    void fetchCompany(companyId, apiKey).then((latest) => {
      if (cancelled) return;
      setCompanies((prev) => [latest, ...prev.filter((row) => row.companyId !== latest.companyId)]);
    }).catch((err) => {
      if (!cancelled) setError(errorText(err));
    });
    return () => {
      cancelled = true;
    };
  }, [apiKey, companyId]);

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
    if (catalogStatus === "loading") return;
    if (catalogStatus === "error") return;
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

  const pollCompany = async (companyId: string) => {
    for (let i = 0; i < 120; i += 1) {
      const company = await fetchCompany(companyId, apiKey);
      const delegation = company.delegations?.[0];
      const status = delegation?.status || "delegated";
      setRunStatus(status);
      setRunProgress((company.tasks || []).map((task) => `${task.title}: ${task.status}`));
      if (status === "completed" || status === "blocked" || status === "failed") return company;
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
    }
    return fetchCompany(companyId, apiKey);
  };

  const companySummary = (company: CompanySnapshot) => {
    const delegation = company.delegations?.[0];
    const lines = (delegation?.outputs || []).map((row) => `${row.title || row.role || "Agent"}: ${row.answer || ""}`.trim());
    const blocked = delegation?.status === "blocked" || delegation?.status === "failed";
    return [
      delegation?.status === "running" || delegation?.status === "delegated"
        ? "Company execution is still running. It continues if this page is closed."
        : `Company execution ended with status ${delegation?.status || "unknown"}.`,
      blocked ? (delegation?.blockedReason || "A department result was blocked and was not stored as completed work.") : "",
      ...(blocked ? [] : lines),
    ].filter(Boolean).join("\n\n");
  };

  const runCompany = async (message: string) => {
    if (!liveAvailable) {
      setError("No live model is configured, so the AI CEO cannot execute this request.");
      return;
    }
    let company = selectedCompany || companies.find((row) => row.companyId === companyChoice) || companies.find((row) => row.default) || companies[0];
    if (!company && apiKey) {
      company = await ensureCompany(apiKey);
      setCompanies((prev) => [company!, ...prev.filter((row) => row.companyId !== company!.companyId)]);
      setCompanyChoice(company.companyId);
    }
    if (!company) {
      setError("Sign in to run work in the default company.");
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
      const delegationId = delegated.delegation?.delegationId || delegated.company.delegations?.[0]?.delegationId;
      setRunStatus(delegationId ? "delegated" : "delegation recorded");
      const accepted = delegationId
        ? "The AI CEO accepted the objective and started department execution."
        : "The company recorded the objective. No delegation id was returned.";
      setItems((prev) => [...prev, { role: "assistant", text: accepted }]);
      await appendAgentSessionMessage(sessionId, { role: "assistant", content: accepted, meta: { mode: "company", companyId: company.companyId } }, apiKey);
      if (delegationId) {
        const latest = await pollCompany(company.companyId);
        setCompanies((prev) => prev.map((row) => (row.companyId === latest.companyId ? latest : row)));
        const summary = companySummary(latest);
        setItems((prev) => [...prev, { role: "assistant", text: summary }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: company.companyId, status: latest.delegations?.[0]?.status } }, apiKey);
      }
      refreshSessions();
      setActiveSessionId(sessionId);
      if (!location.pathname.startsWith(`/companies/${company.companyId}`)) {
        navigate(`/companies/${company.companyId}/ceo`);
      }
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
  const refreshCompanies = useCallback(() => {
    if (!apiKey) return;
    void listCompanies(apiKey).then(setCompanies).catch((err) => setError(errorText(err)));
  }, [apiKey]);

  return (
    <div className={`narna-app ${collapsed ? "is-collapsed" : ""} ${drawer ? "drawer-open" : ""}`} data-theme={theme}>
      <aside className="app-sidebar">
        <div className="app-brand">
          <button type="button" className="app-icon" onClick={() => { setCollapsed((value) => { localStorage.setItem(SIDEBAR_KEY, value ? "0" : "1"); return !value; }); }} aria-label="Toggle sidebar">☰</button>
          <Link to="/" className="app-wordmark">NARNA</Link>
        </div>
        <button type="button" className="app-new" onClick={() => { setItems([]); setFiles([]); setActiveSessionId(""); setMode("chat"); navigate("/"); setDrawer(false); }} aria-label="New task"><span className="app-new-short">+</span><span className="app-new-label">New task</span></button>
        <nav className="app-links" aria-label="Workspace">
          <p className="app-nav-group app-nav-label">Workspace</p>
          <NavLink to="/" end onClick={() => setDrawer(false)} aria-label="Chat"><NavGlyph name="chat" /><span className="app-nav-label">Chat</span></NavLink>
          <NavLink to="/companies" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="My Companies"><NavGlyph name="companies" /><span className="app-nav-label">My Companies</span></NavLink>
          <NavLink to="/agents" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="AI Workforce"><NavGlyph name="agents" /><span className="app-nav-label">AI Workforce</span></NavLink>
          <NavLink to="/workflows" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="Automation"><NavGlyph name="workflows" /><span className="app-nav-label">Automation</span></NavLink>
          <p className="app-nav-group app-nav-label">Business</p>
          <NavLink to="/social-business" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="Social business"><NavGlyph name="shop" /><span className="app-nav-label">Social business</span></NavLink>
          <p className="app-nav-group app-nav-label">Platform</p>
          <NavLink to="/connections" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="Connections"><NavGlyph name="integrations" /><span className="app-nav-label">Connections</span></NavLink>
          <NavLink to="/knowledge" onClick={(event) => { if (!apiKey) { event.preventDefault(); openAccount(); } setDrawer(false); }} aria-label="Knowledge"><NavGlyph name="knowledge" /><span className="app-nav-label">Knowledge</span></NavLink>
          <NavLink to="/settings" onClick={() => setDrawer(false)} aria-label="Settings"><NavGlyph name="settings" /><span className="app-nav-label">Settings</span></NavLink>
        </nav>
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
        <div className="app-account">
          {apiKey ? (
            <>
              <button type="button" aria-label="Sign out" onClick={() => { localStorage.removeItem(KEY); setApiKey(""); setPlanName("free"); setItems([]); setActiveSessionId(""); navigate("/"); }}><NavGlyph name="signout" /><span className="app-nav-label">Sign out</span></button>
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
        <header className={`app-top${page === "chat" ? "" : " is-compact"}`}>
          <button type="button" className="app-icon app-drawer-btn" onClick={() => setDrawer((value) => !value)} aria-label="Open navigation">☰</button>
          <div>
            {page === "chat" ? <p className="app-kicker">NARNA</p> : null}
            <h1>{page === "chat" ? (conversationId ? (openSession?.title || "Task") : "New task") : page === "agent" ? (selectedSkill?.name || "Agent") : page === "agents" ? "Agents" : page === "company" ? (selectedCompany?.name || "AI Company") : page === "companies" ? "My Companies" : page === "workflows" ? "Automation" : page === "knowledge" ? "Knowledge" : page === "connections" || page === "integrations" ? "Connections" : page === "social" ? "Social business" : page === "settings" ? "Settings" : page}</h1>
          </div>
          <div className="app-top-actions">
            <button type="button" className="app-theme-btn" onClick={toggleTheme} aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}>
              {theme === "dark" ? "Light" : "Dark"}
            </button>
            {page !== "social" && <button type="button" className="app-context-btn" onClick={() => { if (!apiKey) { openAccount(); return; } setMenuId(null); setContextOpen((value) => !value); }}>{contextOpen ? "Hide context" : "Context"}</button>}
          </div>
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

        {apiKey && page === "agent" && agentId && (
          <AgentProfile
            apiKey={apiKey}
            skillId={agentId}
            name={selectedSkill?.name || "Agent"}
            onDeleted={() => {
              listAgentSkills(apiKey).then(setSkills).catch((err) => setError(errorText(err)));
              navigate("/agents");
            }}
          />
        )}
        {apiKey && page === "company" && !selectedCompany && (
          <p className="app-muted" style={{ padding: "16px 24px" }}>Loading this company…</p>
        )}
        {apiKey && page === "company" && selectedCompany && (
          <CompanyCommand
            apiKey={apiKey}
            company={selectedCompany}
            companies={companies}
            section={companySection}
            liveAvailable={liveAvailable}
            onSection={(section) => navigate(`/companies/${selectedCompany.companyId}/${section}`)}
            onSwitch={(id) => navigate(`/companies/${id}/${companySection}`)}
            onCompany={(next) => {
              void fetchCompany(next.companyId, apiKey).then((latest) => {
                setCompanies((prev) => prev.map((row) => (row.companyId === latest.companyId ? latest : row)));
              }).catch((err) => setError(errorText(err)));
            }}
          />
        )}
        {!needsAccount && (page === "chat" || page === "agent" || (page === "company" && Boolean(selectedCompany))) ? (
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
            catalogStatus={catalogStatus}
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
          <AgentsPane
            apiKey={apiKey}
            skills={skills}
            onChanged={() => {
              listAgentSkills(apiKey).then(setSkills).catch((err) => setError(errorText(err)));
            }}
          />
        )}

        {apiKey && page === "companies" && (
          <CompanyDirectory
            apiKey={apiKey}
            companies={companies}
            templates={templates}
            onOpen={(id) => navigate(`/companies/${id}`)}
            onCreated={(company) => {
              setCompanies((prev) => [company, ...prev]);
              navigate(`/companies/${company.companyId}`);
            }}
            onChanged={refreshCompanies}
          />
        )}

        {apiKey && page === "workflows" && <WorkflowsPane apiKey={apiKey} />}
        {apiKey && page === "knowledge" && <KnowledgePane apiKey={apiKey} />}
        {apiKey && (page === "connections" || page === "integrations") && <ConnectionsPane apiKey={apiKey} skills={skills} />}
        {apiKey && page === "social" && <div className="app-social"><ShopApp embedded /></div>}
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
                  <option value="light">Light — white background</option>
                  <option value="dark">Dark — black background</option>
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
  const [member, setMember] = useState(false);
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
      <form className="app-login-card" onSubmit={(event) => {
        if (!member) {
          void submit(event, "login");
          return;
        }
        event.preventDefault();
        setBusy(true);
        setError(null);
        void fetch(`${API_BASE}/v1/shop/member-login`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email: email.trim(), password }),
        }).then(async (res) => {
          const body = await res.json().catch(() => ({}));
          if (!res.ok) throw new Error(typeof body.detail === "string" ? body.detail : "Team sign-in failed");
          if (body.shopId) localStorage.setItem(SHOP_STORAGE, String(body.shopId));
          onReady(body.apiKey);
        }).catch((err) => setError(errorText(err))).finally(() => setBusy(false));
      }}>
        <p className="app-kicker">NARNA</p>
        <h1>Sign in to NARNA</h1>
        <p className="app-muted">Give the agent a task. It can use workspace tools and connected apps.</p>
        <SocialLoginButtons next="/app" className="app-social-login" />
        <label>Email<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" required /></label>
        <label>Password<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" required minLength={8} /></label>
        {error && <p className="app-error">{error}</p>}
        <button type="submit" disabled={busy}>{member ? "Sign in as team member" : "Sign in"}</button>
        {!member && <button type="button" disabled={busy} onClick={(event) => void submit(event, "signup")}>Create account</button>}
        <button type="button" className="app-login-switch" disabled={busy} onClick={() => { setMember((value) => !value); setError(null); }}>{member ? "Owner sign in" : "Team member"}</button>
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
  catalogStatus: "loading" | "ready" | "error";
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
      : (props.liveAvailable ? "Uses tools and connected apps" : props.catalogStatus === "loading" ? "Loading models" : "No live model");
  return (
    <div className={`app-chat ${empty ? "is-empty" : ""}`}>
      <div className="app-log" ref={props.logRef}>
        {props.loading && <p className="app-muted">Loading conversation…</p>}
        {empty && props.page !== "company" && (
          <div className="app-welcome">
            <p className="app-kicker">NARNA</p>
            <h2>{props.page === "agent" && props.selectedSkill ? `Assign work to ${props.selectedSkill.name}` : props.page === "company" && props.selectedCompany ? `Delegate to ${props.selectedCompany.name}` : "What should the agent do?"}</h2>
            <p>{props.page === "agent" ? "The task runs through the agent runtime with this agent." : props.page === "company" ? "The AI CEO plans the objective, department agents execute it, and blocked results stay visible." : "Assign a task. Signed-in chat uses the default company, workspace skills, and Social business knowledge when those sources exist."}</p>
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
            {!props.liveAvailable && <option value="">{props.catalogStatus === "loading" ? "Loading models" : "No live model configured"}</option>}
            {props.models.map((model) => <option key={model.id} value={model.id}>{model.label}</option>)}
          </select>
          {props.mode === "agent" && (
            <select value={props.skillId} onChange={(event) => props.setSkillId(event.target.value)} aria-label="Agent">
              <option value="">NARNA agent</option>
              {props.skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
            </select>
          )}
          {props.mode === "company" && (
            <select value={props.companyChoice || props.companies.find((row) => row.default)?.companyId || props.companies[0]?.companyId || ""} onChange={(event) => props.setCompanyChoice(event.target.value)} aria-label="AI Company">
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
          placeholder={props.mode === "company" || props.liveAvailable ? "Assign a task to the agent" : props.catalogStatus === "loading" ? "Loading models" : "No live model is configured"}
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

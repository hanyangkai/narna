import { FormEvent, type MouseEvent, lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState, type CSSProperties, type RefObject } from "react";
import { AnimatePresence, motion } from "motion/react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { handVideosToEditor, isVideoFile } from "../shop/videoApi";
import {
  appendAgentSessionMessage,
  askNarna,
  cancelAskTurn,
  cancelWorkRun,
  decideApproval,
  decideRunApproval,
  listRuns,
  createAgentSession,
  createCompanyObjective,
  delegateCompanyObjective,
  branchAgentSession,
  deleteAgentSession,
  fetchAgentModelCatalog,
  fetchAgentSkillMarkdown,
  fetchBillingStatus,
  fetchCompany,
  fetchGuestModelCatalog,
  fetchGuestQuota,
  fetchOrganization,
  saveOrganization,
  ensureCompany,
  getAgentSession,
  listAgentSessions,
  listAgentSkills,
  listArtifacts,
  listCompanies,
  listCompanyTemplates,
  listScopedMemory,
  loginWithPassword,
  requestRecovery,
  regenerateAgentSession,
  organizeAgentSession,
  renameAgentSession,
  signupAccount,
  type AgentAskResponse,
  type RunsBoard,
  type AgentModelChoice,
  type AgentSessionSummary,
  type CompanySnapshot,
  type CompanyTemplate,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import { FileDownloads } from "../../components/FileDownloads";
import { BorderBeam } from "../../components/fx/BorderBeam";
import { NavIcon } from "../../components/fx/NavIcon";
import { Num } from "../../components/fx/Num";
import ShinyText from "../../components/fx/ShinyText";
import SpotlightCard from "../../components/fx/SpotlightCard";
import { EASE, scrollToEnd, SPRING } from "../../components/fx/easing";
import { usePolling } from "../../hooks/usePolling";
import { copyText } from "../../lib/copyText";
import { CHAT_FILE_TYPES, type ChatFile, MAX_CHAT_FILES, readChatFile } from "../../lib/chatFiles";
import { NAV, navItemFor, navTabFor } from "../../lib/nav";
import { TodayTiles } from "./TodayTiles";
import { MobileNav } from "./MobileNav";
import { agentName } from "../../lib/agentText";
import { findMention, insertMention, mentionQuery, suggestTargets, type MentionTarget } from "../../lib/mentions";
import { approvalText, blockedWords, statusWord, stepKey, summarizeSteps } from "../../lib/steps";
import SocialLoginButtons from "../../components/SocialLoginButtons";
import { ConnectionsPane } from "./ConnectionsPane";
import { UsageBillingPane } from "./UsageBillingPane";
import { AgentProfile, AgentsPane, KnowledgePane, WorkflowsPane } from "./ModulePanes";
import { EmployeeCustomize } from "./EmployeeCustomize";
import { CompanyCustomize } from "./CompanyCustomize";
import { ProjectChatBar, ProjectsPane } from "./ProjectsPane";
import { RunsPane } from "./RunsPane";
import { displayDepartment } from "../../lib/departments";
import { FormCard, ProviderForms } from "./FormCard";
import { QuoteCard } from "./QuoteCard";
import { WorkCard, type WorkStep } from "./WorkCard";
import { DeskPane } from "./DeskPane";
import { MoneyPane } from "./MoneyPane";
import { NetworkPane } from "./NetworkPane";
import { LearnPane } from "./LearnPane";
import { SettingsExtras } from "./SettingsExtras";
import { COMPANY_SECTIONS, CompanyCommand, CompanyDirectory, type CompanySection } from "./CompanyCenter";
import { SpaceCard } from "../spaces/SpaceCard";
import { listSpaces, spaceChat, withoutPageCode, writingPage, type Space } from "../spaces/spacesApi";
import { useSpaceWords } from "../spaces/text";
import ShopApp from "../shop/ShopApp";
import { API_BASE, SHOP_STORAGE } from "../shop/shopApi";
import { en } from "../../i18n/en";
import { vi } from "../../i18n/vi";
import { useLang } from "../../i18n";
import { markShopEntry, homeAfterSignIn } from "../../shopAccount";
import type { TranslationKey } from "../../i18n/en";
import "./app.css";

const BoardsHome = lazy(() => import("../boards/BoardsHome").then((m) => ({ default: m.BoardsHome })));
const SpacesHome = lazy(() => import("../spaces/SpacesHome").then((m) => ({ default: m.SpacesHome })));
const SpaceView = lazy(() => import("../spaces/SpaceView").then((m) => ({ default: m.SpaceView })));
const DocsPane = lazy(() => import("../docs/DocsPane"));
const GlassButton = lazy(() => import("../../components/fx/GlassButton"));
const NavLink = motion.create(Link);

const KEY = "uap_api_key";
const THEME_KEY = "narna_app_theme";
const SIDEBAR_KEY = "narna_app_sidebar";

function readStoredTheme(): "light" | "dark" {
  const stored = localStorage.getItem(THEME_KEY);
  if (stored === "dark" || stored === "light") return stored;
  if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) return "dark";
  return "light";
}

const RISE = { hidden: { opacity: 0, y: 14 }, show: { opacity: 1, y: 0, transition: { duration: 0.5, ease: [...EASE] } } } as const;

const NO_TARGETS: MentionTarget[] = [];

type Mode = "chat" | "agent" | "company";
type ChatMeta = AgentAskResponse & { mode?: string; companyId?: string; runId?: string; status?: string; attached?: Array<{ name: string; docId?: string }> };
type ChatItem = { role: "user" | "assistant"; text: string; meta?: ChatMeta };
type Skill = { skillId: string; name: string; tags?: string[] };

const OWNER_STARTERS = ["chat.starterQuote", "chat.starterCash", "chat.starterFile", "chat.starterReport"] as const;
const STARTERS = ["chat.starterService", "chat.starterReport", "chat.starterMorning", "chat.starterReview"] as const;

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

const BUSY_TEXT = { en: en["app.tooMany"], vi: vi["app.tooMany"] };

/** The two ways the server says that the saved sign-in no longer works. */
const KEY_ENDED = /invalid API key|authentication required/;

function errorText(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  if (raw.includes("rate_limited") || raw.includes("Quá nhiều yêu cầu")) {
    return BUSY_TEXT[document.documentElement.lang === "vi" ? "vi" : "en"];
  }
  if (KEY_ENDED.test(raw)) return (document.documentElement.lang === "vi" ? vi : en)["app.keyEnded"];
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown; error?: unknown };
    if (parsed.error === "rate_limited") return BUSY_TEXT[document.documentElement.lang === "vi" ? "vi" : "en"];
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

/** Put a heading that a model wrote mid-line on its own line. Code blocks stay as they are. */
function presentReply(text: string): string {
  return text
    .split(/(```[\s\S]*?(?:```|$))/)
    .map((part) => (part.startsWith("```") ? part : part.replace(/([.!?:])[ \t]+(#{1,3}[ \t]+)/g, "$1\n\n$2")))
    .join("");
}

const TRIAL_NOTE = "Chưa kết nối mô hình trực tiếp, nên đây là câu trả lời thử.";

/** On a phone the tab row scrolls. Keep the open tab in view. */
function showTab(node: HTMLAnchorElement | null) {
  const row = node?.parentElement;
  if (node && row) row.scrollLeft = node.offsetLeft - (row.clientWidth - node.offsetWidth) / 2;
}

function historyPreview(preview?: string): string {
  const text = (preview || "").trim();
  const ended = text.match(/^Workforce run wfrun_[a-z0-9]+ ended with status (\w+)/i);
  if (ended) return `Company run ${ended[1]}`;
  if (/^Workforce run wfrun_/i.test(text)) return "Company run";
  if (text.startsWith("The company accepted the objective")) return "Company accepted the objective";
  // One plain line: the list has no room for Markdown.
  return text
    .replace(/```[\s\S]*?(```|$)/g, " ")
    .replace(/(^|\s)(#{1,6}|>|[-*+])\s+/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/\*\*|__|`/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

function TrialReply({ text }: { text: string }) {
  const source = presentReply(text);
  if (!source.includes(TRIAL_NOTE)) return <AskMarkdown source={source} />;
  const [lead, rest = ""] = source.split(TRIAL_NOTE);
  const body = rest.replace(/^\s*Việc đã nhận:\s*/i, "").trim();
  return (
    <div className="app-trial">
      {lead.trim() ? <AskMarkdown source={lead.trim()} /> : null}
      <p className="app-trial-note">{TRIAL_NOTE}</p>
      {body ? <AskMarkdown source={body} /> : null}
    </div>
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

function routeMode(pathname: string): "chat" | "agents" | "agent" | "companies" | "company" | "projects" | "project" | "runs" | "desk" | "memory" | "notifications" | "network" | "learn" | "documents" | "workflows" | "knowledge" | "integrations" | "connections" | "settings" | "social" | "money" | "boards" | "spaces" | "space" {
  if (pathname.startsWith("/social-business") || pathname.startsWith("/app/social-business")) return "social";
  if (/^\/projects\/[^/]+/.test(pathname)) return "project";
  if (pathname.startsWith("/projects")) return "projects";
  if (/^\/spaces\/[^/]+/.test(pathname)) return "space";
  if (pathname.startsWith("/spaces")) return "spaces";
  if (pathname.startsWith("/desk")) return "desk";
  if (pathname.startsWith("/memory")) return "memory";
  if (pathname.startsWith("/notifications")) return "notifications";
  if (pathname.startsWith("/network")) return "network";
  if (pathname.startsWith("/money")) return "money";
  if (pathname.startsWith("/runs")) return "runs";
  if (pathname.startsWith("/boards")) return "boards";
  if (pathname.startsWith("/learn")) return "learn";
  if (pathname.startsWith("/documents")) return "documents";
  if (pathname.startsWith("/agents/") || pathname.startsWith("/app/agents/")) return "agent";
  if (pathname.startsWith("/agents") || pathname.startsWith("/app/agents")) return "agents";
  if (pathname.startsWith("/companies/") || pathname.startsWith("/app/companies/")) return "company";
  if (pathname.startsWith("/companies") || pathname.startsWith("/app/companies")) return "companies";
  if (pathname.startsWith("/workflows") || pathname.startsWith("/app/workflows")) return "workflows";
  if (pathname.startsWith("/knowledge") || pathname.startsWith("/app/knowledge")) return "knowledge";
  if (pathname.startsWith("/connections") || pathname.startsWith("/integrations") || pathname.startsWith("/admin/integrations") || pathname.startsWith("/app/connections") || pathname.startsWith("/app/integrations") || pathname.startsWith("/app/admin/integrations")) return "connections";
  if (pathname.startsWith("/settings") || pathname.startsWith("/app/settings") || pathname.startsWith("/billing") || pathname.startsWith("/app/billing")) return "settings";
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
  const projectId = params.projectId;
  const spaceId = params.spaceId;
  const spaceWords = useSpaceWords();
  const companySection = (COMPANY_SECTIONS.some(([id]) => id === params.section) ? params.section : "overview") as CompanySection;
  const { t, lang, setLang } = useLang();

  const [apiKey, setApiKey] = useState(storedKey);
  const [theme, setTheme] = useState<"light" | "dark">(readStoredTheme);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(SIDEBAR_KEY) === "1");
  const [drawer, setDrawer] = useState(false);
  const [contextOpen, setContextOpen] = useState(false);
  const [query, setQuery] = useState("");
  const draft = (location.state as { draft?: string } | null)?.draft;
  useEffect(() => { if (draft) setInput(draft); }, [draft, location.key]);
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [companies, setCompanies] = useState<CompanySnapshot[]>([]);
  const [templates, setTemplates] = useState<CompanyTemplate[]>([]);
  const [models, setModels] = useState<AgentModelChoice[]>([]);
  const [liveAvailable, setLiveAvailable] = useState(false);
  const [planName, setPlanName] = useState("free");
  const [guestRemaining, setGuestRemaining] = useState<number | null>(null);
  const [loginOpen, setLoginOpen] = useState(() => !localStorage.getItem(KEY) && new URLSearchParams(window.location.search).get("login") === "1");
  const [expired, setExpired] = useState(false);

  const [catalogStatus, setCatalogStatus] = useState<"loading" | "ready" | "error">("loading");
  const [mode, setMode] = useState<Mode>("chat");
  const [skillId, setSkillId] = useState("");
  const [companyChoice, setCompanyChoice] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [runBoard, setRunBoard] = useState<RunsBoard | null>(null);
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<ChatFile[]>([]);
  const [reading, setReading] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState("");
  const [streamText, setStreamText] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loadingSession, setLoadingSession] = useState(false);
  const [lastUser, setLastUser] = useState("");
  const [deciding, setDeciding] = useState("");
  const [runStatus, setRunStatus] = useState("");
  const [runProgress, setRunProgress] = useState<WorkStep[]>([]);
  const [runGoal, setRunGoal] = useState<{ title: string; who: string } | null>(null);
  const [menuId, setMenuId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<{ kind: "rename" | "delete"; sessionId: string; title: string } | null>(null);
  const [renameValue, setRenameValue] = useState("");
  const [skillMarkdown, setSkillMarkdown] = useState("");
  const [artifacts, setArtifacts] = useState<Array<{ artifactId: string; title: string }>>([]);
  const [memories, setMemories] = useState<Array<{ memoryId: string; text: string }>>([]);
  const [readOnly, setReadOnly] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState(conversationId || "");
  const [spaces, setSpaces] = useState<Space[] | null>(null);
  const [spacesFailed, setSpacesFailed] = useState(false);
  const [spaceChanges, setSpaceChanges] = useState(0);
  const [spaceChatOpen, setSpaceChatOpen] = useState(() => window.innerWidth > 900);
  const [queued, setQueued] = useState("");
  const pathNow = useRef(location.pathname);
  const recoveredRuns = useRef(new Set<string>());
  const abortRef = useRef<AbortController | null>(null);
  const turnRef = useRef<string>("");
  const logRef = useRef<HTMLDivElement>(null);

  useEffect(() => { pathNow.current = location.pathname; }, [location.pathname]);

  const refreshSpaces = useCallback(() => {
    if (!apiKey) { setSpaces(null); return; }
    listSpaces(apiKey).then((rows) => { setSpaces(rows); setSpacesFailed(false); }).catch(() => setSpacesFailed(true));
  }, [apiKey]);
  useEffect(refreshSpaces, [refreshSpaces]);

  // Every page has a chat of its own. SpaceView says which one, once the page is open.
  useEffect(() => {
    if (!spaceId) return;
    const clear = () => { setActiveSessionId(""); setError(null); };
    clear();
    return clear;
  }, [spaceId]);

  const selectedModel = models[0];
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

  const copyShared = (sessionId: string) => {
    void branchAgentSession(sessionId, apiKey).then((copy) => {
      refreshSessions();
      navigate(`/chat/${copy.sessionId}`);
    }).catch((err) => setError(errorText(err)));
  };

  const toggleTheme = () => setTheme((value) => (value === "dark" ? "light" : "dark"));

  const refreshSessions = (search = query) => {
    if (!apiKey) {
      const rows = readGuestThreads().filter((thread) => !search || thread.title.toLowerCase().includes(search.toLowerCase()));
      setSessions(rows.map((thread) => ({ sessionId: thread.id, title: thread.title, preview: thread.items[thread.items.length - 1]?.text || "", channel: "guest" })));
      return;
    }
    listAgentSessions(apiKey, search || undefined)
      .then((rows) => setSessions(rows.filter((session) => session.channel !== "company-ceo")))
      .catch((err) => { if (KEY_ENDED.test(String(err))) sessionExpired(); else setError(errorText(err)); });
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
    fetchOrganization(apiKey).then((row) => {
      let browserZone = "";
      try {
        browserZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
      } catch {
        browserZone = "";
      }
      if (!row.updatedAt && row.timezone === "UTC" && browserZone && browserZone !== "UTC") {
        return saveOrganization({
          name: row.name || "",
          industry: row.industry || "",
          about: row.about || "",
          timezone: browserZone,
          budgetUsd: row.budgetUsd ?? null,
        }, apiKey);
      }
      return undefined;
    }).catch(() => undefined);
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
    setReadOnly(false);
    if (!sessionId) {
      setItems([]);
      setLoadingSession(false);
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
        setReadOnly(session.mine === false);
        setItems((session.messages || [])
          .filter((message) => message.role === "user" || message.role === "assistant")
          .map((message) => ({
            role: message.role === "user" ? "user" : "assistant",
            text: message.content || "",
            meta: message.meta as ChatMeta | undefined,
          })));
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
    if (recoveredRuns.current.has(sessionId) || items.some((item) => item.text.includes("Company execution ended with status") || (item.role === "assistant" && item.meta?.status))) return;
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

  const onFiles = async (list: FileList | File[] | null) => {
    if (!list?.length) return;
    const incoming = [...list];
    const videos = incoming.filter(isVideoFile);
    if (videos.length) {
      // Videos are cut on their own page; what was typed so far goes along as the request.
      handVideosToEditor(videos, input);
      setInput("");
      navigate("/social-business?tab=videos");
      return;
    }
    if (files.length + reading.length + incoming.length > MAX_CHAT_FILES) {
      setError(`${t("chat.errorFileCount")} ${MAX_CHAT_FILES}.`);
      return;
    }
    setError(null);
    const names = incoming.map((file) => file.name);
    setReading((prev) => [...prev, ...names]);
    // One that cannot be read must not cost the person the others.
    const done = await Promise.allSettled(incoming.map((file) => readChatFile(file, apiKey)));
    setReading((prev) => prev.slice(names.length));
    setFiles((prev) => [...prev, ...done.flatMap((row) => (row.status === "fulfilled" ? [row.value] : []))]);
    const failed = done.flatMap((row) => (row.status === "rejected" ? [errorText(row.reason)] : []));
    if (failed.length) setError(failed.join(" "));
  };

  const sentItem = (text: string): ChatItem => ({ role: "user", text, meta: files.length ? ({ attached: files.map(({ name }) => ({ name })) } as ChatMeta) : undefined });

  const runAsk = async (message: string, skill?: string) => {
    // A signed-in message goes out even when the model list did not load: the server picks the model.
    if (!apiKey && catalogStatus === "loading") return;
    if (!apiKey && (!liveAvailable || !selectedModel)) {
      setError(t("chat.errorGuestModel"));
      return;
    }
    if (!apiKey && guestRemaining === 0) {
      setError(t("chat.errorGuestLimit"));
      setLoginOpen(true);
      return;
    }
    setBusy(true);
    setError(null);
    setLastUser(message);
    setItems((prev) => [...prev, sentItem(message)]);
    setInput("");
    setStreamText("");
    setStatus(t("step.reading"));
    const controller = new AbortController();
    abortRef.current = controller;
    turnRef.current = "";
    const from = pathNow.current;
    let sessionId = activeSessionId || conversationId || "";
    try {
      if (spaceId && !sessionId) sessionId = await spaceChat(spaceId, apiKey);
      const response = await askNarna(message, {
        apiKey: apiKey || undefined,
        guestId: apiKey ? undefined : guestId(),
        sessionId: sessionId || undefined,
        files,
        skillId: apiKey ? skill || undefined : undefined,
        projectId: apiKey ? projectId || undefined : undefined,
        spaceId: apiKey ? spaceId : undefined,
        llmProvider: selectedModel?.provider,
        llmModel: selectedModel?.model || undefined,
        signal: controller.signal,
        onStatus: (phase) => setStatus(phase === "reason" ? t("step.thinking") : t("step.reading")),
        onStep: (tool) => {
          const key = stepKey(tool);
          if (key) setStatus(t(key));
        },
        onReset: () => setStreamText(""),
        onTurn: (turnId) => {
          turnRef.current = turnId;
        },
        onToken: (text) => setStreamText((prev) => prev + text),
      });
      setFiles([]);
      setStreamText("");
      if (response.space) refreshSpaces();
      // The person went to or from a page meanwhile: the answer waits in its own chat.
      if (from !== pathNow.current && (spaceId || pathNow.current.startsWith("/spaces/"))) { refreshSessions(); return; }
      const nextSessionId = response.sessionId || sessionId || `guest_${crypto.randomUUID().replace(/-/g, "")}`;
      setItems((prev) => {
        const next = [...prev, { role: "assistant" as const, text: response.answer, meta: response }];
        if (!apiKey) saveGuestThread(nextSessionId, prev.find((item) => item.role === "user")?.text || message, next);
        return next;
      });
      if (!apiKey && typeof response.guest?.remaining === "number") setGuestRemaining(response.guest.remaining);
      refreshSessions();
      setActiveSessionId(nextSessionId);
      if (spaceId) setSpaceChanges((count) => count + 1);
      else if (response.space && from === pathNow.current) navigate(`/spaces/${response.space.id}`);
      else if (nextSessionId !== conversationId) navigate(`/chat/${nextSessionId}`);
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
      setStreamText("");
    }
  };

  const pollCompany = async (companyId: string) => {
    for (let i = 0; i < 120; i += 1) {
      const company = await fetchCompany(companyId, apiKey);
      const delegation = company.delegations?.[0];
      const status = delegation?.status || "delegated";
      setRunStatus(status);
      const taskIds = (delegation as { taskIds?: string[] } | undefined)?.taskIds || [];
      setRunProgress((company.tasks || [])
        .filter((task) => taskIds.length === 0 || taskIds.includes(task.taskId))
        .map((task) => ({ name: displayDepartment(task.title.split(":")[0], t), status: task.status })));
      if (status === "completed" || status === "blocked" || status === "failed") {
        // The posts reach the approval list a moment after the run ends.
        const waiting = !delegation?.queued && (delegation?.outputs || []).some((row) => row.drafts?.length);
        if (!waiting) return company;
        await new Promise((resolve) => window.setTimeout(resolve, 2500));
        return fetchCompany(companyId, apiKey);
      }
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
    }
    return fetchCompany(companyId, apiKey);
  };

  const taskWord = (status: string) => {
    const key = `task.${status}`;
    return ["task.open", "task.active", "task.done", "task.blocked"].includes(key) ? t(key as "task.open") : status;
  };

  const companySummary = (company: CompanySnapshot) => {
    const delegation = company.delegations?.[0];
    const status = delegation?.status || "";
    if (status === "running" || status === "delegated") return t("company.stillRunning");
    const blocked = status !== "completed";
    const parts = (delegation?.outputs || [])
      .filter((row) => row.role !== "ceo" && (row.skipped || (row.answer || "").trim()))
      .map((row) => {
        const note = row.skipped ? t("company.skipped") : row.blockedReason ? blockedWords(t, row.blockedReason) : "";
        const why = note ? `*${note}*\n\n` : "";
        return `### ${displayDepartment(row.title || row.role || "Agent", t)}\n\n${why}${(row.answer || "").trim()}`;
      });
    const queued = delegation?.queued;
    return [
      blocked ? `**${t("company.needsReview")}** ${blockedWords(t, delegation?.blockedReason)}`.trim() : `**${t("company.completed")}**`,
      ...(queued?.shop ? [`${queued.shop} ${t("company.queuedShop")} [${t("company.queuedShopLink")}](/social-business?tab=approvals)`] : []),
      ...(queued?.affiliate ? [`${queued.affiliate} ${t("company.queuedAffiliate")} [${t("company.queuedAffiliateLink")}](/social-business?tab=af-today)`] : []),
      ...(queued?.report ? [`${queued.report} ${t("company.queuedReport")}`] : []),
      ...parts,
    ].join("\n\n");
  };

  const companyMeta = (company: string, answer: string, sessionId: string, status?: string): ChatMeta => ({
    answer, dqs: null, guardian: null, decisionId: "", sessionId, modelsUsed: [], sources: [], mode: "company", companyId: company, status,
  });

  /** `goal` is the message without the company's name in front. */
  const runCompany = async (message: string, companyKey?: string, goal = message) => {
    if (catalogStatus === "ready" && !liveAvailable) {
      setError(t("company.ceoNoModel"));
      return;
    }
    let company = companies.find((row) => row.companyId === companyKey) || selectedCompany || companies.find((row) => row.companyId === companyChoice) || companies.find((row) => row.default) || companies[0];
    if (!company && apiKey) {
      company = await ensureCompany(apiKey);
      setCompanies((prev) => [company!, ...prev.filter((row) => row.companyId !== company!.companyId)]);
      setCompanyChoice(company.companyId);
    }
    if (!company) {
      setError(t("chat.errorCompanySignIn"));
      return;
    }
    setBusy(true);
    setError(null);
    setLastUser(message);
    setItems((prev) => [...prev, sentItem(message)]);
    setInput("");
    setRunStatus("");
    setRunProgress([]);
    setRunGoal({ title: goal, who: company.name });
    try {
      let sessionId = activeSessionId || conversationId || "";
      if (!sessionId) {
        const created = await createAgentSession(apiKey, { channel: "app-company", title: goal.slice(0, 80) });
        sessionId = created.sessionId;
      }
      await appendAgentSessionMessage(sessionId, { role: "user", content: message, meta: { mode: "company", companyId: company.companyId, ...(files.length ? { attached: files.map(({ name, docId }) => ({ name, docId })) } : {}) } }, apiKey);
      const objective = await createCompanyObjective(company.companyId, { title: goal.slice(0, 160), detail: goal }, apiKey);
      setRunStatus("delegated");
      const delegated = await delegateCompanyObjective(company.companyId, { objectiveId: objective.objectiveId, runWorkforce: true, files }, apiKey);
      setFiles([]);
      const delegationId = delegated.delegation?.delegationId || delegated.company.delegations?.[0]?.delegationId;
      setRunStatus(delegationId ? "running" : "");
      const accepted = delegationId
        ? t("company.accepted")
        : t("company.recorded");
      setItems((prev) => [...prev, { role: "assistant", text: accepted }]);
      await appendAgentSessionMessage(sessionId, { role: "assistant", content: accepted, meta: { mode: "company", companyId: company.companyId } }, apiKey);
      if (delegationId) {
        const latest = await pollCompany(company.companyId);
        setCompanies((prev) => prev.map((row) => (row.companyId === latest.companyId ? latest : row)));
        const summary = companySummary(latest);
        const ended = latest.delegations?.[0]?.status;
        setItems((prev) => [...prev, { role: "assistant", text: summary, meta: companyMeta(company!.companyId, summary, sessionId, ended) }]);
        await appendAgentSessionMessage(sessionId, { role: "assistant", content: summary, meta: { mode: "company", companyId: company.companyId, status: latest.delegations?.[0]?.status } }, apiKey);
      }
      refreshSessions();
      setActiveSessionId(sessionId);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
      setRunGoal(null);
      listRuns(apiKey).then(setRunBoard).catch(() => undefined);
    }
  };

  const targets = useMemo<MentionTarget[]>(() => (apiKey ? [
    ...skills.map((skill) => ({ kind: "agent" as const, id: skill.skillId, name: agentName(skill.name, lang) })),
    ...companies.map((company) => ({ kind: "company" as const, id: company.companyId, name: company.name })),
  ] : []).filter((row, index, all) => all.findIndex((other) => other.kind === row.kind && other.name === row.name) === index), [apiKey, skills, companies, lang]);

  /** Send to whoever the message names with @, else to the current choice. */
  const send = (message: string) => {
    if (spaceId) return runAsk(message);
    const named = findMention(message, targets);
    if (named?.target.kind === "company") return runCompany(message, named.target.id, named.rest || message);
    if (named) return runAsk(message, named.target.id);
    if (mode === "company") return runCompany(message);
    return runAsk(message, mode === "agent" ? agentId || skillId || undefined : undefined);
  };

  const submit = () => {
    const message = input.trim();
    if (!message || busy || reading.length) return;
    if (!apiKey && (mode !== "chat" || spaceId)) {
      setLoginOpen(true);
      return;
    }
    void send(message);
  };

  const retry = () => {
    if (busy) return;
    // send() shows the question again, so the unanswered one goes first.
    setItems((prev) => {
      const last = prev[prev.length - 1];
      return last?.role === "user" && last.text === lastUser ? prev.slice(0, -1) : prev;
    });
    void send(lastUser);
  };

  // A page asked for on the list of pages is made in a new chat, which has to be open first.
  useEffect(() => {
    if (!queued || page !== "chat" || conversationId || activeSessionId) return;
    setQueued("");
    void runAsk(queued);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once for each request
  }, [queued, page, conversationId, activeSessionId]);

  const askForPage = (request: string) => {
    if (busy) { navigate("/", { state: { draft: request } }); return; }
    setItems([]);
    setFiles([]);
    setActiveSessionId("");
    setMode("chat");
    setQueued(request);
    navigate("/");
  };

  const tellFromPage = (text: string) => {
    setInput(text);
    setSpaceChatOpen(true);
    window.setTimeout(() => document.querySelector<HTMLTextAreaElement>(".sp-chat textarea")?.focus(), 50);
  };

  const loadBoard = useCallback(() => listRuns(apiKey).then(setRunBoard), [apiKey]);

  useEffect(() => {
    if (!apiKey) {
      setRunBoard(null);
      return;
    }
    loadBoard().catch(() => undefined);
  }, [apiKey, loadBoard, page]);

  usePolling(loadBoard, 12000, Boolean(apiKey) && page === "chat");

  const decideChat = async (approvalId: string, decision: "approve" | "deny") => {
    if (!apiKey || deciding) return;
    setDeciding(approvalId);
    setError(null);
    try {
      const shopItem = (runBoard?.groups.decide || []).find((row) => String(row.approvalId) === approvalId && row.source === "shop");
      if (shopItem) {
        await decideRunApproval(approvalId, apiKey, { shopId: shopItem.shopId, approve: decision === "approve" }, decision);
        await loadBoard();
        return;
      }
      const result = await decideApproval(approvalId, decision, apiKey);
      const answer = result.ask?.answer || result.run?.answer || "";
      setItems((prev) => prev.map((item) => {
        if (!item.meta?.pendingApprovals?.some((row) => row.approvalId === approvalId)) return item;
        return { ...item, meta: { ...item.meta, pendingApprovals: (item.meta.pendingApprovals || []).filter((row) => row.approvalId !== approvalId) } };
      }).concat(answer ? [{ role: "assistant" as const, text: answer, meta: { ...(result.ask || {}), answer, dqs: null, guardian: null, decisionId: "", sessionId: conversationId || activeSessionId || "", modelsUsed: [], sources: [], pendingApprovals: result.ask?.pendingApprovals } }] : []));
      const board = await listRuns(apiKey);
      setRunBoard(board);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setDeciding("");
    }
  };

  const regenerate = async (index: number) => {
    const sessionId = activeSessionId || conversationId;
    if (!sessionId || busy) return;
    const previous = items.slice(0, index).reverse().find((item) => item.role === "user");
    const byCompany = items[index]?.meta?.mode === "company" ? items[index].meta?.companyId : undefined;
    if (previous && (byCompany || (mode === "company" && !spaceId))) {
      const named = findMention(previous.text, targets);
      setItems((prev) => prev.slice(0, prev.map((item) => item.role).lastIndexOf("user", index)));
      await runCompany(previous.text, byCompany, named?.rest || previous.text);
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
      // send() shows the question again, so the old one goes too.
      setItems((prev) => prev.slice(0, Math.max(0, prev.slice(0, index).map((item) => item.role).lastIndexOf("user"))));
      await send(next.message);
    } catch (err) {
      setError(errorText(err));
    }
  };

  const navItem = navItemFor(location.pathname);
  const navTab = navTabFor(location.pathname);
  const navPages = navItem.tabs.find((tab) => tab.path === navTab)?.pages || [];
  const waitingCount = (runBoard?.groups.decide || []).length;
  const needsAccount = !apiKey && page !== "chat" && page !== "settings";
  const openSpace = Boolean(apiKey) && page === "space";
  const openAccount = () => setLoginOpen(true);
  const sessionExpired = () => {
    // Another tab may have signed in again already: use that key before asking.
    const latest = storedKey();
    if (latest && latest !== apiKey) {
      setApiKey(latest);
      return;
    }
    localStorage.removeItem(KEY);
    setApiKey("");
    setPlanName("free");
    setItems([]);
    setActiveSessionId("");
    setExpired(true);
    setLoginOpen(true);
  };
  const refreshCompanies = useCallback(() => {
    if (!apiKey) return;
    void listCompanies(apiKey).then(setCompanies).catch((err) => setError(errorText(err)));
  }, [apiKey]);

  const chatPane = (
    <ChatPane
      page={page === "project" ? "chat" : page}
      spaceId={spaceId}
      loading={loadingSession}
      items={items}
      streamText={streamText}
      status={status}
      work={busy && runGoal ? { ...runGoal, status: runStatus || "running", steps: runProgress } : null}
      sessionId={conversationId || activeSessionId}
      onCopyShared={readOnly ? () => copyShared(conversationId || activeSessionId) : undefined}
      targets={spaceId ? NO_TARGETS : targets}
      onCancelRun={(runId) => { void cancelWorkRun(runId, apiKey).then(loadBoard).catch((err) => setError(errorText(err))); }}
      shopSetup={Boolean(apiKey) && companies.some((row) => row.business) && !companies.some((row) => row.business?.facebookConnected)}
      busy={busy}
      input={input}
      setInput={setInput}
      files={files}
      setFiles={setFiles}
      reading={reading}
      liveAvailable={liveAvailable}
      signedIn={Boolean(apiKey)}
      catalogStatus={catalogStatus}
      mode={spaceId ? "chat" : mode}
      setMode={(next) => { if (!apiKey && next !== "chat") { openAccount(); return; } setMode(next); }}
      skills={skills}
      skillId={skillId}
      setSkillId={setSkillId}
      companies={companies}
      companyChoice={companyChoice}
      setCompanyChoice={setCompanyChoice}
      selectedSkill={spaceId ? undefined : selectedSkill}
      skillMarkdown={skillMarkdown}
      selectedCompany={selectedCompany}
      onFiles={onFiles}
      onSubmit={submit}
      onStop={stop}
      onCopy={copyText}
      onRegenerate={(index) => void regenerate(index)}
      onDecide={(approvalId, decision) => void decideChat(approvalId, decision)}
      deciding={deciding}
      onSignIn={openAccount}
      board={spaceId ? null : runBoard}
      logRef={logRef}
      theme={theme}
      starters={apiKey ? OWNER_STARTERS : STARTERS}
      guestLocked={!apiKey && guestRemaining === 0}
      apiKey={apiKey}
    />
  );

  return (
    <div className={`narna-app ${collapsed ? "is-collapsed" : ""} ${drawer ? "drawer-open" : ""}`} data-theme={theme}>
      <aside className="app-sidebar">
        <div className="app-brand">
          <button type="button" className="app-icon" onClick={() => { setCollapsed((value) => { localStorage.setItem(SIDEBAR_KEY, value ? "0" : "1"); return !value; }); }} aria-label={t("nav.toggleSidebar")}>☰</button>
          <Link to="/" className="app-wordmark"><img src="/favicon-192.png" alt="" width={24} height={24} />NARNA</Link>
        </div>
        <button type="button" className="app-new" onClick={() => { setItems([]); setFiles([]); setActiveSessionId(""); setMode("chat"); navigate("/"); setDrawer(false); }} aria-label={t("nav.newTask")}><span className="app-new-short">+</span><span className="app-new-label">{t("nav.newTask")}</span></button>
        <nav className="app-links" aria-label={t("nav.workspace")}>
          {NAV.map((item) => (
            <NavLink
              key={item.id}
              to={item.path}
              initial="rest"
              animate="rest"
              whileHover="play"
              whileTap="play"
              className={navItem.id === item.id ? "active" : undefined}
              aria-current={navItem.id === item.id ? "page" : undefined}
              aria-label={item.id === "work" && waitingCount > 0 ? `${t(item.label)}, ${waitingCount} ${t("nav.waiting")}` : t(item.label)}
              onClick={(event) => {
                if (!apiKey && !item.guest) {
                  event.preventDefault();
                  openAccount();
                }
                setDrawer(false);
              }}
            >
              {navItem.id === item.id ? <motion.span layoutId="app-nav-pill" className="app-nav-pill" transition={SPRING} /> : null}
              <NavIcon name={item.icon} />
              <span className="app-nav-label">{t(item.label)}</span>
              {item.id === "work" && waitingCount > 0 ? <span className="app-nav-count"><Num value={waitingCount} lang={lang} /></span> : null}
            </NavLink>
          ))}
        </nav>
        {apiKey ? (
          <nav className="app-spaces" aria-label={spaceWords.title}>
            <div>
              <Link to="/spaces" onClick={() => setDrawer(false)}>{spaceWords.title}</Link>
              <Link to="/spaces" aria-label={spaceWords.add} title={spaceWords.add} onClick={() => setDrawer(false)}>+</Link>
            </div>
            {(spaces || []).filter((row) => row.pinned || row.id === spaceId).slice(0, 12).map((row) => (
              <Link key={row.id} to={`/spaces/${row.id}`} title={row.title} className={row.id === spaceId ? "active" : undefined} aria-current={row.id === spaceId ? "page" : undefined} onClick={() => { setDrawer(false); if (row.id === spaceId && window.innerWidth <= 900) setSpaceChatOpen(false); }}>
                <span aria-hidden="true">{row.icon}</span><span className="app-nav-label">{row.title}</span>
              </Link>
            ))}
          </nav>
        ) : null}
        <label className="app-search">
          <span className="sr-only">{t("nav.searchConversations")}</span>
          <input value={query} onChange={(event) => { setQuery(event.target.value); refreshSessions(event.target.value); }} placeholder={t("nav.searchConversations")} />
        </label>
        <nav className="app-history" aria-label={t("nav.recent")}>
          {filteredSessions.length === 0 && <p className="app-muted">{t("nav.noConversations")}</p>}
          {filteredSessions.map((session) => (
            <div key={session.sessionId} className={`app-history-row ${conversationId === session.sessionId ? "active" : ""}`}>
              <button type="button" onClick={() => { navigate(`/chat/${session.sessionId}`); setDrawer(false); }}>
                <strong>{session.title || t("nav.untitled")}</strong>
                {session.shared ? <small>{t(session.mine === false ? "nav.sharedWithMe" : "nav.sharedByMe")}</small> : null}
                <span>{historyPreview(session.preview)}</span>
              </button>
              <button type="button" className="app-more" aria-label={t("nav.conversationActions")} aria-expanded={menuId === session.sessionId} onClick={(event) => { event.stopPropagation(); setMenuId(menuId === session.sessionId ? null : session.sessionId); }}>•••</button>
              {menuId === session.sessionId && apiKey && session.mine === false && (
                <div className="app-menu" onClick={(event) => event.stopPropagation()}>
                  <button type="button" onClick={() => { copyShared(session.sessionId); setMenuId(null); }}>{t("nav.copyChat")}</button>
                </div>
              )}
              {menuId === session.sessionId && apiKey && session.mine !== false && (
                <div className="app-menu" onClick={(event) => event.stopPropagation()}>
                  <button type="button" onClick={() => {
                    setRenameValue(session.title || "");
                    setDialog({ kind: "rename", sessionId: session.sessionId, title: session.title || "" });
                    setMenuId(null);
                  }}>{t("nav.rename")}</button>
                  <button type="button" onClick={() => {
                    void organizeAgentSession(session.sessionId, { shared: !session.shared }, apiKey).then(() => refreshSessions()).catch((err) => setError(errorText(err)));
                    setMenuId(null);
                  }}>{t(session.shared ? "nav.unshareChat" : "nav.shareChat")}</button>
                  <button type="button" onClick={() => {
                    setDialog({ kind: "delete", sessionId: session.sessionId, title: session.title || "this conversation" });
                    setMenuId(null);
                  }}>{t("nav.delete")}</button>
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
                  }}>{t("nav.delete")}</button>
                </div>
              )}
            </div>
          ))}
        </nav>
        <div className="app-account">
          {apiKey ? (
            <>
              <motion.button type="button" initial="rest" animate="rest" whileHover="play" aria-label={t("nav.signOut")} onClick={() => { localStorage.removeItem(KEY); setApiKey(""); setPlanName("free"); setItems([]); setActiveSessionId(""); navigate("/"); }}><NavIcon name="signout" /><span className="app-nav-label">{t("nav.signOut")}</span></motion.button>
            </>
          ) : (
            <>
              <span>{guestRemaining == null ? t("nav.guest") : <><Num value={guestRemaining} lang={lang} /> {t("nav.freeTurns")}</>}</span>
              <button type="button" className="app-signin-btn" aria-label={t("nav.signIn")} onClick={openAccount}>{t("nav.signIn")}</button>
            </>
          )}
        </div>
      </aside>
      {drawer && <motion.button type="button" className="app-backdrop" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.2 }} aria-label={t("nav.closeNav")} onClick={() => setDrawer(false)} />}

      <section className="app-main">
        {!openSpace && <header className={`app-top${page === "chat" ? "" : " is-compact"}`}>
          <button type="button" className="app-icon app-drawer-btn" onClick={() => setDrawer((value) => !value)} aria-label={t("nav.openNav")}>☰</button>
          <div>
            {page === "chat" ? <p className="app-kicker">NARNA</p> : null}
            <h1>{page === "chat" ? (conversationId ? (openSession?.title || t("page.task")) : t("page.newTask")) : page === "agent" ? (selectedSkill?.name || t("page.agent")) : page === "project" ? t("page.projects") : t(navItem.label)}</h1>
          </div>
          <div className="app-top-actions">
            <button type="button" className="app-theme-btn" onClick={() => setLang(lang === "en" ? "vi" : "en")} aria-label={lang === "en" ? t("header.toVi") : t("header.toEn")}>
              {lang === "en" ? t("header.langVi") : t("header.langEn")}
            </button>
            <button type="button" className="app-theme-btn" onClick={toggleTheme} aria-label={theme === "dark" ? t("header.toLight") : t("header.toDark")}>
              {theme === "dark" ? t("header.light") : t("header.dark")}
            </button>
            {page !== "social" && <button type="button" className="app-context-btn" onClick={() => { if (!apiKey) { openAccount(); return; } setMenuId(null); setContextOpen((value) => !value); }}>{contextOpen ? t("header.hideContext") : t("header.context")}</button>}
          </div>
        </header>}

        {error && <div className="app-error" role="alert"><span>{error}</span>{lastUser ? <button type="button" disabled={busy} onClick={retry}>{t("chat.retry")}</button> : null}</div>}
        {!apiKey && page === "chat" && (
          <div className="app-guest-limit">
            <p>{guestRemaining === 0 ? t("auth.guestLimit") : guestRemaining == null ? t("auth.guestChat") : <><Num value={guestRemaining} lang={lang} /> {t("auth.guestWindow")}</>}</p>
            <button type="button" onClick={openAccount}>{t("nav.signIn")}</button>
          </div>
        )}

        {apiKey && navTab && (
          <nav className="app-tabs" aria-label={t(navItem.label)}>
            {navItem.tabs.map((tab) => (
              <Link key={tab.path} to={tab.path} ref={navTab === tab.path ? showTab : undefined} className={navTab === tab.path ? "active" : undefined} aria-current={navTab === tab.path ? "page" : undefined}>{t(tab.label)}{navTab === tab.path ? <motion.span layoutId={`app-tab-${navItem.id}`} className="app-tab-line" transition={SPRING} /> : null}</Link>
            ))}
          </nav>
        )}
        {apiKey && navPages.length > 0 && (
          <nav className="app-subtabs" aria-label={t(navItem.tabs.find((tab) => tab.path === navTab)!.label)}>
            {navPages.map((row) => <Link key={row.path} to={row.path} aria-current={location.pathname.startsWith(row.path) ? "page" : undefined}>{t(row.label)}</Link>)}
          </nav>
        )}

        {needsAccount ? (
          <div className="app-panel"><div className="app-panel-inner">
            <div className="app-settings-card">
              <p><strong>{t("auth.required")}</strong></p>
              <p className="app-muted">{t("auth.guestOpen")}</p>
              <button type="button" className="app-signin-btn" onClick={openAccount}>{t("nav.signIn")}</button>
            </div>
          </div></div>
        ) : null}

        {apiKey && page === "agent" && agentId && location.pathname.endsWith("/customize") && (
          <EmployeeCustomize apiKey={apiKey} employeeKey={agentId} />
        )}
        {apiKey && page === "agent" && agentId && !location.pathname.endsWith("/customize") && (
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
          <p className="app-muted" style={{ padding: "16px 24px" }}>{t("company.loading")}</p>
        )}
        {apiKey && page === "company" && companyId && location.pathname.endsWith("/customize") && (
          <CompanyCustomize apiKey={apiKey} companyId={companyId} />
        )}
        {apiKey && page === "company" && selectedCompany && !location.pathname.endsWith("/customize") && (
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
        {apiKey && page === "project" && projectId && <ProjectChatBar apiKey={apiKey} projectId={projectId} />}
        {!needsAccount && !location.pathname.endsWith("/customize") && (page === "chat" || page === "project" || page === "agent" || (page === "company" && Boolean(selectedCompany) && companySection !== "connections" && companySection !== "workflows" && companySection !== "settings")) ? chatPane : null}

        {apiKey && page === "agents" && (
          <AgentsPane
            apiKey={apiKey}
            skills={skills}
            onChanged={() => {
              listAgentSkills(apiKey).then(setSkills).catch((err) => setError(errorText(err)));
            }}
          />
        )}

        {apiKey && page === "projects" && <ProjectsPane apiKey={apiKey} />}
        {apiKey && page === "runs" && <RunsPane apiKey={apiKey} />}
        {apiKey && page === "spaces" && <Suspense fallback={null}><SpacesHome spaces={spaces} failed={spacesFailed} onRetry={refreshSpaces} onAsk={askForPage} /></Suspense>}
        {openSpace && spaceId ? (
          <Suspense fallback={null}>
            <SpaceView key={spaceId} id={spaceId} apiKey={apiKey} changes={spaceChanges} chat={chatPane} chatOpen={spaceChatOpen} setChatOpen={setSpaceChatOpen}
              onOpened={setActiveSessionId} onDrawer={() => setDrawer(true)} onTell={tellFromPage} onListChanged={refreshSpaces} />
          </Suspense>
        ) : null}
        {apiKey && page === "boards" && <Suspense fallback={null}><BoardsHome /></Suspense>}
        {apiKey && (page === "desk" || page === "memory" || page === "notifications") && <DeskPane key={page} apiKey={apiKey} part={page === "desk" ? "goals" : page} />}
        {apiKey && page === "network" && <NetworkPane apiKey={apiKey} />}
        {apiKey && page === "money" && <MoneyPane apiKey={apiKey} />}
        {apiKey && page === "learn" && <LearnPane apiKey={apiKey} />}
        {apiKey && page === "documents" && <Suspense fallback={null}><DocsPane apiKey={apiKey} docId={params.docId} /></Suspense>}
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
        {apiKey && page === "social" && <div className="app-social"><ShopApp key={apiKey} embedded onSignedOut={sessionExpired} /></div>}
        {page === "settings" && (
          <div className="app-panel"><div className={`app-panel-inner${location.pathname.startsWith("/billing") || location.pathname.startsWith("/app/billing") ? " app-panel-wide" : ""}`}>
            {location.pathname.startsWith("/billing") || location.pathname.startsWith("/app/billing") ? (
              apiKey ? <UsageBillingPane apiKey={apiKey} onPlan={setPlanName} /> : (
                <div className="app-settings-card">
                  <h1>{t("billing.title")}</h1>
                  <p className="app-muted">{t("settings.signInUpgrade")}</p>
                  <button type="button" className="app-signin-btn" onClick={openAccount}>{t("settings.signInToUpgrade")}</button>
                </div>
              )
            ) : apiKey ? (
              <div className="app-settings-card">
                <p><strong>{t("settings.accountPlan")}</strong> {planName === "cloud" || planName === "pro" ? "Pro" : planName === "team" ? "Team" : planName === "business" ? "Business" : "Free"}</p>
                <p><Link to="/billing">{t("billing.title")}</Link></p>
              </div>
            ) : (
              <div className="app-settings-card">
                <p><strong>{t("settings.plans")}</strong></p>
                <p className="app-muted">{t("settings.signInUpgrade")}</p>
                <button type="button" className="app-signin-btn" onClick={openAccount}>{t("settings.signInToUpgrade")}</button>
              </div>
            )}
            {!(location.pathname.startsWith("/billing") || location.pathname.startsWith("/app/billing")) && <div className="app-settings-card">
              <label className="app-setting">
                {t("settings.theme")}
                <select value={theme} onChange={(event) => setTheme(event.target.value === "dark" ? "dark" : "light")}>
                  <option value="light">{t("settings.themeLight")}</option>
                  <option value="dark">{t("settings.themeDark")}</option>
                </select>
              </label>
              <label className="app-setting">
                {t("settings.language")}
                <select value={lang} onChange={(event) => setLang(event.target.value === "vi" ? "vi" : "en")}>
                  <option value="en">{t("settings.languageEn")}</option>
                  <option value="vi">{t("settings.languageVi")}</option>
                </select>
              </label>
              {apiKey && <p><Link to="/settings/models">{t("settings.models")}</Link></p>}
              {apiKey && <SettingsExtras apiKey={apiKey} />}
              {apiKey && <p className="app-muted">{t("settings.modelsNote")}</p>}
              <p><Link to="/terms">{t("settings.terms")}</Link> · <Link to="/privacy">{t("settings.privacy")}</Link></p>
            </div>}
          </div></div>
        )}
        <MobileNav
          active={navItem.id}
          waiting={waitingCount}
          signedIn={Boolean(apiKey)}
                    onLocked={openAccount}
          onNavigate={() => setDrawer(false)}
        />
      </section>

      {contextOpen && (
        <aside className="app-context">
          <h2>{t("header.context")}</h2>
          <p><strong>{t("chat.modeLabel")}</strong> {mode === "company" ? t("page.company") : t("page.agent")}</p>
          {selectedSkill && <p><strong>{t("page.agent")}</strong> {selectedSkill.name}</p>}
          {selectedCompany && <p><strong>{t("chat.company")}</strong> {selectedCompany.name}</p>}
          {runStatus && <p><strong>{t("chat.runStatus")}</strong> {statusWord(t, runStatus)}</p>}
          {runProgress.length > 0 && <ul>{runProgress.map((step) => <li key={step.name}>{step.name}: {taskWord(step.status)}</li>)}</ul>}
          {items[items.length - 1]?.meta?.decisionId && <p><strong>{t("chat.decision")}</strong> {items[items.length - 1]?.meta?.decisionId}</p>}
          <h3>{t("chat.artifacts")}</h3>
          {artifacts.length === 0 && <p className="app-muted">{t("chat.noArtifacts")}</p>}
          <ul>{artifacts.slice(0, 8).map((row) => <li key={row.artifactId}>{row.title}</li>)}</ul>
          <h3>{t("chat.memory")}</h3>
          {memories.length === 0 && <p className="app-muted">{t("chat.noMemory")}</p>}
          <ul>{memories.map((row) => <li key={row.memoryId}>{row.text}</li>)}</ul>
        </aside>
      )}
      <AnimatePresence>
      {loginOpen && (
        <motion.div className="app-login-overlay" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }}>
          <LoginScreen
            theme={theme}
            expired={expired}
            onCancel={() => { setLoginOpen(false); setExpired(false); }}
            onReady={(key) => {
              localStorage.setItem(KEY, key);
              setApiKey(key);
              setLoginOpen(false);
              setExpired(false);
              setError(null);
              setGuestRemaining(null);
              setItems([]);
              setActiveSessionId("");
              if (page === "social") markShopEntry();
              const billingPath = location.pathname.startsWith("/billing") || location.pathname.startsWith("/app/billing");
              navigate(billingPath ? "/billing" : homeAfterSignIn());
            }}
          />
        </motion.div>
      )}
      </AnimatePresence>
      <AnimatePresence>
      {dialog && (
        <motion.div className="app-dialog-backdrop" role="presentation" onClick={() => setDialog(null)} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.16 }}>
          <motion.div initial={{ opacity: 0, y: 14, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }} transition={{ duration: 0.26, ease: [...EASE] }} className="app-dialog" role="dialog" aria-modal="true" aria-labelledby="app-dialog-title" onClick={(event) => event.stopPropagation()}>
            <h2 id="app-dialog-title">{dialog.kind === "rename" ? t("chat.renameTitle") : t("chat.deleteTitle")}</h2>
            {dialog.kind === "rename" ? (
              <input value={renameValue} onChange={(event) => setRenameValue(event.target.value)} aria-label={t("chat.conversationTitle")} />
            ) : (
              <p>{t("nav.delete")} “{dialog.title}”? {t("chat.deleteConfirm")}</p>
            )}
            <div className="app-dialog-actions">
              <button type="button" onClick={() => setDialog(null)}>{t("chat.cancel")}</button>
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
              }}>{dialog.kind === "rename" ? t("chat.save") : t("nav.delete")}</button>
            </div>
          </motion.div>
        </motion.div>
      )}
      </AnimatePresence>
    </div>
  );
}

function LoginScreen({ onReady, onCancel, theme, expired }: { onReady: (key: string) => void; onCancel?: () => void; theme: string; expired?: boolean }) {
  const { t } = useLang();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [member, setMember] = useState(false);
  const [linkSent, setLinkSent] = useState(false);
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

  // Accounts opened without a password sign in with an email link.
  const sendLink = async () => {
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) {
      setError(t("auth.linkNeedsEmail"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await requestRecovery(email.trim(), window.location.pathname.startsWith("/social-business") || homeAfterSignIn() !== "/" ? "shop" : undefined);
      setLinkSent(true);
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
        <h1>{t("auth.title")}</h1>
        <p className="app-muted">{expired ? t("auth.expired") : t("auth.lead")}</p>
        <SocialLoginButtons next={window.location.pathname.startsWith("/social-business") || homeAfterSignIn() !== "/" ? "/social-business" : "/app"} labelPrefix={t("auth.continueWith")} className="app-social-login" />
        <label>{t("auth.email")}<input value={email} onChange={(event) => setEmail(event.target.value)} type="email" required /></label>
        <label>{t("auth.password")}<input value={password} onChange={(event) => setPassword(event.target.value)} type="password" required minLength={8} /></label>
        {error && <p className="app-error">{error}</p>}
        <button type="submit" disabled={busy}>{member ? t("auth.teamSignIn") : t("nav.signIn")}</button>
        {!member && <button type="button" disabled={busy} onClick={(event) => void submit(event, "signup")}>{t("auth.createAccount")}</button>}
        {!member && (linkSent
          ? <p className="app-muted" role="status">{t("auth.linkSent")}</p>
          : <button type="button" className="app-login-switch" disabled={busy} onClick={() => void sendLink()}>{t("auth.sendLink")}</button>)}
        <button type="button" className="app-login-switch" disabled={busy} onClick={() => { setMember((value) => !value); setError(null); }}>{member ? t("auth.ownerSignIn") : t("auth.teamMember")}</button>
        {onCancel && <button type="button" onClick={onCancel}>{t("auth.continueGuest")}</button>}
        <p className="app-muted"><Link to="/billing">{t("settings.plans")}</Link> · <Link to="/terms">{t("settings.terms")}</Link> · <Link to="/privacy">{t("settings.privacy")}</Link></p>
      </form>
    </div>
  );
}

function ChatPane({ logRef, ...props }: {
  page: string;
  spaceId?: string;
  loading: boolean;
  items: ChatItem[];
  streamText: string;
  work?: { title: string; who: string; status: string; steps: WorkStep[] } | null;
  sessionId?: string;
  onCopyShared?: () => void;
  targets: MentionTarget[];
  onCancelRun: (runId: string) => void;
  shopSetup?: boolean;
  status: string;
  busy: boolean;
  input: string;
  setInput: (value: string) => void;
  files: ChatFile[];
  setFiles: (files: ChatFile[]) => void;
  reading: string[];
  liveAvailable: boolean;
  signedIn: boolean;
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
  onFiles: (list: FileList | File[] | null) => void;
  onSubmit: () => void;
  onStop: () => void;
  onCopy: (text: string) => Promise<boolean>;
  onRegenerate: (index: number) => void;
  onDecide?: (approvalId: string, decision: "approve" | "deny") => void;
  deciding?: string;
  onSignIn?: () => void;
  board?: RunsBoard | null;
  logRef: RefObject<HTMLDivElement>;
  theme: "light" | "dark";
  starters: readonly string[];
  guestLocked?: boolean;
  apiKey?: string;
}) {
  const empty = props.items.length === 0 && !props.streamText && !props.loading;
  const [toolsOpen, setToolsOpen] = useState(false);
  const [copied, setCopied] = useState<{ index: number; done: boolean } | null>(null);
  const { t, lang } = useLang();
  const w = useSpaceWords();
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const pinned = useRef(true);
  const lastTop = useRef(0);
  const shown = useRef<{ session?: string; count: number }>({ count: 0 });
  const [away, setAway] = useState(false);
  const [dropping, setDropping] = useState(false);

  const onScroll = () => {
    const log = logRef.current;
    if (!log) return;
    const left = log.scrollHeight - log.scrollTop - log.clientHeight;
    if (left < 80) pinned.current = true;
    else if (log.scrollTop < lastTop.current) pinned.current = false;
    lastTop.current = log.scrollTop;
    setAway(!pinned.current && left > 240);
  };

  // New text keeps the end in view, unless the person scrolled up to read.
  useEffect(() => {
    const log = logRef.current;
    if (!log) return;
    const last = shown.current;
    const added = props.items.length - last.count;
    const sent = added > 0 && props.items[props.items.length - 1]?.role === "user";
    const opened = last.count === 0 || (added !== 0 && last.session !== props.sessionId);
    shown.current = { session: props.sessionId, count: props.items.length };
    if (opened || sent) pinned.current = true;
    if (!pinned.current) return;
    if (opened || added <= 0) log.scrollTop = log.scrollHeight;
    else scrollToEnd(log);
  }, [props.items, props.streamText, props.status, props.sessionId]);

  // The box grows while the person types and goes back to one row once the text is sent.
  useEffect(() => {
    if (!props.input && inputRef.current) inputRef.current.style.height = "";
  }, [props.input]);

  const { onCopyShared } = props;
  // The code of a page is long and is not for reading.
  const building = writingPage(props.streamText);
  const streamText = building ? withoutPageCode(props.streamText) : props.streamText;
  const targetLabel = props.mode === "company"
    ? (props.selectedCompany?.name || t("chat.selectCompany"))
    : (props.selectedSkill ? agentName(props.selectedSkill.name, lang) : t("chat.narnaAgent"));
  // A step that a message below already asks about is shown there, not twice.
  const asked = new Set(props.items.flatMap((item) => (item.meta?.pendingApprovals || []).map((row) => String(row.approvalId))));
  const decide = (props.board?.groups.decide || []).filter((row) => !asked.has(String(row.approvalId)));
  // A run that waits for an answer is already shown with its buttons.
  const working = (props.board?.groups.working || []).filter((row) => row.status !== "waiting_approval" && !(props.busy && row.sessionId && row.sessionId === props.sessionId));
  const typed = props.busy ? null : mentionQuery(props.input);
  const matches = typed === null || findMention(props.input, props.targets) ? [] : suggestTargets(props.targets, typed);
  const sourceName = (source: string) => t(source === "company" ? "runs.sourceCompany" : source === "shop" ? "runs.sourceShop" : "runs.sourceChat");
  // While the keyboard is open, a press must not blur the text box: the layout would move and the tap would miss its button.
  const keepTyping = (event: MouseEvent) => {
    const target = event.target as Element;
    if (document.activeElement === inputRef.current && target.closest("button, a, label") && !target.matches("input, textarea, select")) event.preventDefault();
  };
  const copy = async (index: number, text: string) => {
    const done = await props.onCopy(text);
    setCopied({ index, done });
    window.setTimeout(() => setCopied((now) => (now?.index === index ? null : now)), 2000);
  };
  return (
    <div className={`app-chat ${empty ? "is-empty" : ""}`} onMouseDown={keepTyping}>
      <div className="app-log" ref={logRef} onScroll={onScroll}>
        {props.loading && <p className="app-muted">{t("chat.loadingConversation")}</p>}
        {empty && props.page !== "company" && (
          <motion.div className="app-welcome" initial="hidden" animate="show" variants={{ show: { transition: { staggerChildren: 0.06 } } }}>
            <motion.img variants={RISE} className="app-welcome-mark" src="/favicon-192.png" alt="" width={64} height={64} />
            <motion.h2 variants={RISE}>{props.page === "agent" && props.selectedSkill ? t("chat.agentTitle").replace("{name}", props.selectedSkill.name) : props.page === "company" && props.selectedCompany ? t("chat.companyTitle").replace("{name}", props.selectedCompany.name) : props.page === "space" ? w.chatEmpty : t("chat.welcomeTitle")}</motion.h2>
            <motion.p variants={RISE}>{props.page === "agent" ? t("chat.agentLead") : props.page === "company" ? t("chat.companyLead") : props.page === "space" ? w.chatLead : t("chat.welcomeLead")}</motion.p>
            {props.page === "chat" && props.apiKey ? <motion.div variants={RISE}><TodayTiles apiKey={props.apiKey} waiting={props.board?.groups.decide.length ?? 0} /></motion.div> : null}
            {props.page === "chat" && (
              <motion.div className="app-starters" variants={RISE}>
                {props.starters.map((starter) => (
                  <SpotlightCard key={starter} className="app-starter" theme={props.theme} spotlightColor="#00c2d7" intensity={props.theme === "dark" ? 0.22 : 0.6} borderGlow={0.9} spotlightSize={180} proximity={0} style={{ "--spotlight-card-surface": "var(--app-surface)", "--spotlight-card-shadow": "none" } as CSSProperties}>
                    <button type="button" onClick={() => { props.setInput(t(starter as TranslationKey)); inputRef.current?.focus(); }}>{t(starter as TranslationKey)}</button>
                  </SpotlightCard>
                ))}
              </motion.div>
            )}
            {props.page === "chat" && props.shopSetup ? (
              <motion.div className="app-setup-links" variants={RISE}>
                    <Link to="/social-business?tab=channels">{t("chat.setupFacebook")}</Link>
                    <Link to="/social-business?tab=sc-products">{t("chat.setupProducts")}</Link>
                    <Link to="/workflows">{t("chat.setupRoutines")}</Link>
              </motion.div>
            ) : null}
          </motion.div>
        )}
        {props.items.map((item, index) => (
          <motion.article key={`${item.role}-${index}`} className={`app-msg ${item.role}`} initial={index === props.items.length - 1 ? { opacity: 0, y: 14 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.38, ease: [...EASE] }}>
            <p className="app-msg-role">{item.role === "user" ? t("chat.you") : "NARNA"}</p>
            {item.role === "assistant" && item.meta?.mode === "company" && item.meta.status ? (
              <p className="app-work-head"><strong>{props.companies.find((row) => row.companyId === item.meta?.companyId)?.name || t("page.company")}</strong><span className={`app-work-status is-${item.meta.status}`}>{statusWord(t, item.meta.status)}</span></p>
            ) : null}
            <div className="app-msg-body">{item.role === "assistant" ? <AssistantBody text={item.meta?.space ? withoutPageCode(item.text) : item.text} /> : <AskMarkdown source={item.text} />}</div>
            {item.role === "assistant" && (item.meta?.spaceProblem || (item.meta?.space && item.meta.space.id !== props.spaceId)) ? <SpaceCard space={item.meta.space || undefined} problem={item.meta.spaceProblem} /> : null}
            {item.role === "user" && item.meta?.attached?.length ? <ul className="app-files">{item.meta.attached.map((file, at) => <li key={at}><span>{file.name}</span></li>)}</ul> : null}
            <FileDownloads files={item.meta?.space ? item.meta.files?.filter((file) => file.format !== "html") : item.meta?.files} apiKey={props.apiKey} />
            {item.role === "assistant" && item.meta?.serviceQuote ? (
              <>
                <QuoteCard options={item.meta.serviceQuote} sessionId={props.sessionId || ""} apiKey={props.apiKey || ""} onSignIn={props.onSignIn} />
                <ProviderForms providers={item.meta.serviceQuote.providers} sessionId={props.sessionId || ""} apiKey={props.apiKey || ""} onSignIn={props.onSignIn} />
              </>
            ) : null}
            {item.role === "assistant" && item.meta?.formFill ? (
              <FormCard url={item.meta.formFill.url} details={item.meta.formFill.details} sessionId={props.sessionId || ""} apiKey={props.apiKey || ""} onSignIn={props.onSignIn} />
            ) : null}
            {item.role === "assistant" && item.meta?.workflowId ? (
              <p className="app-muted"><Link to="/workflows">{t("chat.openWorkflow")}</Link></p>
            ) : null}
            {item.role === "assistant" && item.meta?.toolsUsed?.length ? (
              <div className="app-tool-results">
                {summarizeSteps(item.meta.toolsUsed).map((step) => (
                  <p key={step.key} className="app-muted">
                    {step.failed ? "" : "✓ "}{t(step.key)}
                    {step.account ? ` · ${step.account}` : ""}
                    {step.failed ? ` · ${t("step.failed")}` : ""}
                    {step.connectPath ? <> · <Link to={connectHref(step.connectPath)}>{t("step.connect")}</Link></> : null}
                  </p>
                ))}
              </div>
            ) : null}
            {(item.meta?.pendingApprovals || []).map((approval) => (
              <div key={approval.approvalId} className="app-approval">
                <span>{t("chat.needsApproval")}{approval.detail ? <small className="app-approval-detail">{approval.detail}</small> : null}</span>
                <button type="button" disabled={Boolean(props.deciding)} onClick={() => approval.approvalId && props.onDecide?.(approval.approvalId, "approve")}>{t(props.deciding === String(approval.approvalId) ? "chat.workingNow" : "runs.approve")}</button>
                <button type="button" disabled={Boolean(props.deciding)} onClick={() => approval.approvalId && props.onDecide?.(approval.approvalId, "deny")}>{t("runs.deny")}</button>
              </div>
            ))}
            {item.role === "assistant" && (
              <div className="app-msg-actions">
                <button type="button" aria-live="polite" onClick={() => void copy(index, item.text)}>{t(copied?.index !== index ? "chat.copy" : copied.done ? "chat.copied" : "chat.copyFailed")}</button>
                {onCopyShared ? null : <button type="button" onClick={() => props.onRegenerate(index)}>{t("chat.regenerate")}</button>}
              </div>
            )}
          </motion.article>
        ))}
        {streamText && <article className="app-msg assistant"><p className="app-msg-role">NARNA</p><div className="app-msg-body"><AskMarkdown source={presentReply(streamText)} /></div></article>}
        {props.status && <p className="app-status" role="status"><ShinyText color={props.theme === "dark" ? "#8a8a8a" : "#71717a"} shineColor={props.theme === "dark" ? "#a5f3fc" : "#00a9bd"} speed={1.6} delay={0.3}>{building ? w.writing : props.status}</ShinyText></p>}
        {props.work ? <WorkCard title={props.work.title} who={props.work.who} status={props.work.status} steps={props.work.steps} /> : null}
        {working.slice(0, 3).map((row) => {
          const last = [...(row.toolTrace || [])].reverse().map((step) => stepKey(step.tool || "")).find(Boolean);
          return (
            <WorkCard key={row.runId} title={row.title || row.goal || t("chat.workingNow")} who={last ? t(last) : undefined} status={row.status}>
              {row.sessionId && row.sessionId !== props.sessionId ? <Link to={`/chat/${row.sessionId}`}>{t("workflow.openChat")}</Link> : null}
              <button type="button" onClick={() => props.onCancelRun(row.runId)}>{t("runs.cancel")}</button>
            </WorkCard>
          );
        })}
        {working.length > 3 ? <p className="app-muted app-work-more"><Link to="/runs">+{working.length - 3} {t("runs.more")}</Link></p> : null}
        {decide.map((item) => (
          <WorkCard key={`${item.source}-${item.approvalId}`} title={approvalText(t, item)} who={sourceName(String(item.source))} status="waiting_approval" detail={item.detail}>
            <button type="button" className="is-main" disabled={Boolean(props.deciding)} onClick={() => item.approvalId && props.onDecide?.(String(item.approvalId), "approve")}>{t(props.deciding === String(item.approvalId) ? "chat.workingNow" : "runs.approve")}</button>
            <button type="button" disabled={Boolean(props.deciding)} onClick={() => item.approvalId && props.onDecide?.(String(item.approvalId), "deny")}>{t("runs.deny")}</button>
          </WorkCard>
        ))}
      </div>
      {onCopyShared ? (
        <div className="app-composer app-shared-note">
          <p className="app-muted">{t("chat.sharedReadOnly")}</p>
          <button type="button" className="app-send" onClick={onCopyShared}>{t("nav.copyChat")}</button>
        </div>
      ) : (
      <form className={`app-composer ${dropping ? "is-dropping" : ""}`} data-drop={t("attach.drop")} onSubmit={(event) => { event.preventDefault(); props.onSubmit(); }}
        onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) { event.preventDefault(); setDropping(true); } }}
        onDragLeave={(event) => { if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDropping(false); }}
        onDrop={(event) => { if (!event.dataTransfer.files.length) return; event.preventDefault(); setDropping(false); props.onFiles([...event.dataTransfer.files]); }}>
        <AnimatePresence>
          {away ? (
            <motion.div className="app-to-latest" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 10 }} transition={{ duration: 0.2, ease: [...EASE] }}>
              <Suspense fallback={null}>
                <GlassButton label={t("chat.toLatest")} light={props.theme === "light"} onClick={() => { pinned.current = true; setAway(false); if (logRef.current) scrollToEnd(logRef.current, 620); }}>
                  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M12 5v14M6 13l6 6 6-6" /></svg>
                </GlassButton>
              </Suspense>
            </motion.div>
          ) : null}
        </AnimatePresence>
        <div className={`app-composer-box ${toolsOpen ? "tools-open" : ""}`}>
        {props.busy ? <BorderBeam size={140} duration={3.6} /> : null}
        {props.page === "chat" && props.mode !== "chat" ? (
          <p className="app-handed">{t("chat.handedTo")} <strong>{targetLabel}</strong><button type="button" onClick={() => props.setMode("chat")}>{t("chat.remove")}</button></p>
        ) : null}
        {matches.length > 0 ? (
          <ul className="app-mentions" aria-label={t("chat.mentionList")}>
            {matches.map((row) => (
              <li key={`${row.kind}-${row.id}`}>
                <button type="button" onMouseDown={(event) => event.preventDefault()} onClick={() => { props.setInput(insertMention(props.input, row.name)); inputRef.current?.focus(); }}>
                  <strong>{row.name}</strong><span>{row.kind === "company" ? t("page.company") : t("chat.namedAgent")}</span>
                </button>
              </li>
            ))}
          </ul>
        ) : null}
        <div className="app-composer-tools">
          <select value={props.mode} onChange={(event) => props.setMode(event.target.value as Mode)} aria-label={t("chat.mode")}>
            <option value="chat">{t("page.agent")}</option>
            <option value="agent">{t("chat.namedAgent")}</option>
            <option value="company">{t("page.company")}</option>
          </select>
          {props.mode === "agent" && (
            <select value={props.skillId} onChange={(event) => props.setSkillId(event.target.value)} aria-label={t("page.agent")}>
              <option value="">{t("chat.narnaAgent")}</option>
              {props.skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{agentName(skill.name, lang)}</option>)}
            </select>
          )}
          {props.mode === "company" && (
            <select value={props.companyChoice || props.companies.find((row) => row.default)?.companyId || props.companies[0]?.companyId || ""} onChange={(event) => props.setCompanyChoice(event.target.value)} aria-label={t("page.company")}>
              {props.companies.map((company) => <option key={company.companyId} value={company.companyId}>{company.name}</option>)}
            </select>
          )}
        </div>
        {props.selectedSkill && props.mode === "agent" && (
          <div className="app-agent-card">
            <p className="app-muted">{visibleTags(props.selectedSkill.tags).join(" · ") || t("chat.workspaceAgent")}</p>
            {props.skillMarkdown && <p>{skillSummary(props.skillMarkdown, props.selectedSkill.name)}</p>}
          </div>
        )}
        {props.signedIn && props.page !== "company" && !props.liveAvailable && props.catalogStatus === "ready" && (
          <p className="app-muted app-composer-note">{t("chat.noLiveNote")}</p>
        )}
        {props.files.length + props.reading.length > 0 && (
          <ul className="app-files">
            {props.files.map((file) => (
              <li key={file.docId || file.name}><span>{file.name}</span><button type="button" onClick={() => props.setFiles(props.files.filter((row) => row !== file))}>{t("chat.remove")}</button></li>
            ))}
            {props.reading.map((name, index) => <li key={`${name}-${index}`} className="is-reading" role="status"><span>{t("attach.reading")} {name}</span></li>)}
          </ul>
        )}
        <textarea
          ref={inputRef}
          value={props.input}
          onChange={(event) => {
            props.setInput(event.target.value);
            event.currentTarget.style.height = "auto";
            event.currentTarget.style.height = `${Math.min(event.currentTarget.scrollHeight, 160)}px`;
          }}
          placeholder={props.page === "company" && props.selectedCompany ? t("chat.assignTo").replace("{name}", props.selectedCompany.name) : props.mode === "company" || props.liveAvailable || props.signedIn ? t("chat.assign") : props.catalogStatus === "loading" ? t("chat.loadingModels") : t("chat.noModelTask")}
          rows={1}
          onPaste={(event) => {
            // Text copied from Excel also carries a picture of the cells. The text is what the person wants.
            if (!event.clipboardData.files.length || event.clipboardData.getData("text/plain")) return;
            event.preventDefault();
            props.onFiles([...event.clipboardData.files]);
          }}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey) {
              event.preventDefault();
              if (matches.length > 0) {
                props.setInput(insertMention(props.input, matches[0].name));
                return;
              }
              props.onSubmit();
            }
          }}
        />
        <div className="app-composer-actions">
          <label className="app-attach">
            {t("chat.attach")}
            <input type="file" multiple accept={`${CHAT_FILE_TYPES},video/*`} onChange={(event) => { props.onFiles(event.target.files); event.target.value = ""; }} />
          </label>
          {props.signedIn && props.page === "chat" ? <button type="button" className="app-attach" aria-expanded={toolsOpen} onClick={() => setToolsOpen((value) => !value)}>{t("chat.advanced")}</button> : null}
          {props.busy ? <button type="button" className="app-send" onClick={props.onStop}>{t("chat.stop")}</button> : <button type="submit" className="app-send" onMouseDown={(event) => event.preventDefault()} disabled={props.guestLocked || props.reading.length > 0 || (props.mode !== "company" && !props.liveAvailable && !props.signedIn)}>{t("chat.send")}</button>}
        </div>
        </div>
      </form>
      )}
    </div>
  );
}

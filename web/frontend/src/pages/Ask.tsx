import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  askNarna,
  cancelAskTurn,
  branchAgentSession,
  decideApproval,
  deleteAgentSession,
  editAgentMessage,
  exportArtifactFile,
  getAgentSession,
  listAgentSessions,
  listAgentSkills,
  recordAgentOutcome,
  regenerateAgentSession,
  organizeAgentSession,
  renameAgentSession,
  saveArtifact,
  type AgentAskResponse,
  type AgentSessionSummary,
} from "../api";
import { extractAskArtifacts, type AskArtifact } from "../askArtifacts";
import AskArtifactPanel from "../components/AskArtifactPanel";
import AskDisclosure from "../components/AskDisclosure";
import { AskMarkdown } from "../components/AskMarkdown";
import { FileDownloads } from "../components/FileDownloads";
import ExperienceNav from "../components/ExperienceNav";
import { BRAND } from "../brand";

const QUICK_STARTS = [
  "Draft a one-page project brief",
  "Compare two options and recommend one",
  "Turn this idea into a checklist",
  "Explain a risk and how to reduce it",
];

const PIN_KEY = "narna_ask_pins";

type ChatItem = {
  role: "user" | "assistant";
  text: string;
  meta?: AgentAskResponse;
  feedback?: "up" | "down";
};

const SESSION_KEY = "narna_ask_session";

function readFileAsText(file: File): Promise<{ name: string; text: string; preview?: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error);
    if (file.type.startsWith("image/")) {
      reader.onload = () =>
        resolve({
          name: file.name,
          text: `[image: ${file.name}]`,
          preview: String(reader.result || ""),
        });
      reader.readAsDataURL(file);
      return;
    }
    reader.onload = () =>
      resolve({ name: file.name, text: String(reader.result || "").slice(0, 12000) });
    reader.readAsText(file);
  });
}

function statusLabel(phase: string): string {
  if (phase === "start") return "Đang đọc việc";
  if (phase === "reason") return "Đang làm";
  return "Đang làm";
}

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

export default function Ask() {
  const [input, setInput] = useState("");
  const [items, setItems] = useState<ChatItem[]>([]);
  const [sessionId, setSessionId] = useState<string | undefined>(
    () => localStorage.getItem(SESSION_KEY) || undefined
  );
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [sessionQuery, setSessionQuery] = useState("");
  const [historyOpen, setHistoryOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [status, setStatus] = useState("Working");
  const [error, setError] = useState<string | null>(null);
  const [files, setFiles] = useState<Array<{ name: string; text: string; preview?: string }>>([]);
  const [quota, setQuota] = useState<{ used?: number; hard?: number | null }>({});
  const [installHint, setInstallHint] = useState(false);
  const [llmProvider] = useState(() => localStorage.getItem("narna_llm_provider") || "openrouter");
  const [llmApiKey] = useState(() => localStorage.getItem("narna_llm_key") || "");
  const [llmModel, setLlmModel] = useState(() => localStorage.getItem("narna_llm_model") || "");
  const [askMode, setAskMode] = useState(() => localStorage.getItem("narna_ask_mode") || "cheap");
  const [jsonMode, setJsonMode] = useState(() => localStorage.getItem("narna_ask_json") === "1");
  const [thinkingMode, setThinkingMode] = useState(() => localStorage.getItem("narna_ask_thinking") === "1");
  const [showArchived, setShowArchived] = useState(false);
  const turnRef = useRef<string | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [lastUserMessage, setLastUserMessage] = useState("");
  const [streamText, setStreamText] = useState("");
  const [timeline, setTimeline] = useState<string[]>([]);
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [skillId, setSkillId] = useState("");
  const [activeArtifact, setActiveArtifact] = useState<AskArtifact | null>(null);
  const [artifactOpen, setArtifactOpen] = useState(false);
  const [artifactWidth, setArtifactWidth] = useState(420);
  const [pinnedIds, setPinnedIds] = useState<string[]>(() => {
    try {
      return JSON.parse(localStorage.getItem(PIN_KEY) || "[]") as string[];
    } catch {
      return [];
    }
  });
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const deferredPrompt = useRef<{ prompt: () => Promise<void> } | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const sortedSessions = useMemo(() => {
    const pinned = new Set(pinnedIds);
    return [...sessions].sort((a, b) => {
      const ap = pinned.has(a.sessionId) ? 1 : 0;
      const bp = pinned.has(b.sessionId) ? 1 : 0;
      if (ap !== bp) return bp - ap;
      return String(b.updatedAt || "").localeCompare(String(a.updatedAt || ""));
    });
  }, [sessions, pinnedIds]);

  const openArtifact = (artifact: AskArtifact) => {
    setActiveArtifact(artifact);
    setArtifactOpen(true);
  };

  const togglePin = (sessionIdValue: string) => {
    setPinnedIds((prev) => {
      const next = prev.includes(sessionIdValue)
        ? prev.filter((id) => id !== sessionIdValue)
        : [...prev, sessionIdValue];
      localStorage.setItem(PIN_KEY, JSON.stringify(next));
      return next;
    });
  };

  const exportArtifactPptx = async (artifact: AskArtifact) => {
    const saved = await saveArtifact(
      {
        title: artifact.title,
        text: artifact.content,
        kind: artifact.kind === "code" ? "code" : artifact.kind === "table" ? "table" : "note",
      },
      apiKey()
    );
    const { blob, filename } = await exportArtifactFile(saved.artifactId, "pptx", apiKey());
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename.endsWith(".pptx") ? filename : `${artifact.title}.pptx`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const refreshSessions = (query = sessionQuery) => {
    listAgentSessions(apiKey(), query, showArchived)
      .then(setSessions)
      .catch(() => setSessions([]));
  };

  const rememberSession = (id: string | undefined) => {
    setSessionId(id);
    if (id) localStorage.setItem(SESSION_KEY, id);
    else localStorage.removeItem(SESSION_KEY);
  };

  const startNewChat = () => {
    rememberSession(undefined);
    setItems([]);
    setError(null);
    setHistoryOpen(false);
  };

  const openSession = async (id: string) => {
    try {
      const session = await getAgentSession(id, apiKey());
      const next: ChatItem[] = [];
      for (const message of session.messages || []) {
        if (message.role !== "user" && message.role !== "assistant") continue;
        const meta = message.meta as AgentAskResponse | undefined;
        next.push({
          role: message.role,
          text: message.content,
          meta: message.role === "assistant" && meta?.decisionId ? (meta as AgentAskResponse) : undefined,
        });
      }
      rememberSession(session.sessionId);
      setItems(next);
      setError(null);
      setHistoryOpen(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  useEffect(() => {
    if (!items.length && !loading) return;
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [items, loading]);

  useEffect(() => {
    listAgentSkills(apiKey())
      .then(setSkills)
      .catch(() => setSkills([]));
  }, []);

  useEffect(() => {
    const onBip = (e: Event) => {
      e.preventDefault();
      deferredPrompt.current = e as unknown as { prompt: () => Promise<void> };
      setInstallHint(true);
    };
    window.addEventListener("beforeinstallprompt", onBip);
    return () => window.removeEventListener("beforeinstallprompt", onBip);
  }, []);

  useEffect(() => {
    refreshSessions();
  }, [items.length]);

  useEffect(() => {
    const draft = sessionStorage.getItem("narna_assign_draft");
    if (draft) {
      setInput(draft);
      sessionStorage.removeItem("narna_assign_draft");
    }
    const saved = localStorage.getItem(SESSION_KEY);
    if (saved) void openSession(saved);
    // Restore the last conversation and any assigned project once on mount.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const onInstall = async () => {
    const p = deferredPrompt.current;
    if (!p) return;
    await p.prompt();
    setInstallHint(false);
  };

  const onFeedback = async (idx: number, statusValue: "success" | "fail") => {
    const item = items[idx];
    if (!item?.meta?.decisionId || item.feedback) return;
    try {
      await recordAgentOutcome(item.meta.decisionId, {
        apiKey: apiKey(),
        status: statusValue,
        lesson:
          statusValue === "success"
            ? "User marked outcome helpful"
            : "User marked outcome not helpful — revise approach",
      });
      setItems((prev) =>
        prev.map((row, i) =>
          i === idx ? { ...row, feedback: statusValue === "success" ? "up" : "down" } : row
        )
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const askOptions = () => ({
    apiKey: apiKey(),
    sessionId,
    files: files.map((file) => ({ name: file.name, text: file.text })),
    challenge: false,
    mode: askMode,
    responseFormat: jsonMode ? "json" : undefined,
    thinking: thinkingMode,
    llmProvider: llmApiKey ? llmProvider : undefined,
    llmApiKey: llmApiKey || undefined,
    llmModel: llmApiKey && llmModel ? llmModel : undefined,
    skillId: skillId || undefined,
  });

  const runAsk = async (message: string) => {
    setError(null);
    setLastUserMessage(message);
    setLoading(true);
    setStreamText("");
    setStatus("Understanding request");
    setTimeline(["Đang đọc việc"]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      localStorage.setItem("narna_llm_provider", llmProvider);
      if (llmApiKey) localStorage.setItem("narna_llm_key", llmApiKey);
      if (llmModel) localStorage.setItem("narna_llm_model", llmModel);
      localStorage.setItem("narna_ask_mode", askMode);
      localStorage.setItem("narna_ask_json", jsonMode ? "1" : "0");
      localStorage.setItem("narna_ask_thinking", thinkingMode ? "1" : "0");
      const resp = await askNarna(message, {
        ...askOptions(),
        signal: controller.signal,
        onStatus: (phase) => {
          const label = statusLabel(phase);
          setStatus(label);
          setTimeline((prev) => (prev.includes(label) ? prev : [...prev, label]));
        },
        onTurn: (turnId) => {
          turnRef.current = turnId;
        },
        onToken: (text) => setStreamText((prev) => prev + text),
      });
      rememberSession(resp.sessionId);
      setFiles([]);
      setQuota({
        used: resp.agentTurnsInPeriod,
        hard: resp.agentTurnsHardCap ?? null,
      });
      setStreamText("");
      setItems((prev) => [...prev, { role: "assistant", text: resp.answer, meta: resp }]);
      const found = extractAskArtifacts(resp.answer || "");
      if (found.length) {
        setActiveArtifact(found[0]);
        setArtifactOpen(true);
      }
      refreshSessions();
    } catch (e) {
      if (controller.signal.aborted || (e instanceof DOMException && e.name === "AbortError")) {
        setError("Đã dừng lượt này.");
      } else {
        const text = e instanceof Error ? e.message : String(e);
        setError(text);
        if (text.includes("402") || text.toLowerCase().includes("quota")) {
          setError(
            "Plan quota reached. Use Desktop free (Mac/Windows) with your own LLM key — unlimited, no Pro needed."
          );
        }
      }
    } finally {
      abortRef.current = null;
      setLoading(false);
    }
  };

  const onSend = async () => {
    const message = input.trim();
    if (!message || loading) return;
    const lower = message.toLowerCase();
    if (lower === "/new" || lower === "/reset") {
      startNewChat();
      setInput("");
      return;
    }
    if (lower === "/clear") {
      setItems([]);
      setInput("");
      return;
    }
    if (lower === "/help") {
      setItems((prev) => [
        ...prev,
        {
          role: "assistant",
          text:
            "Lệnh: /help /new /clear /tools /memory /jobs /cron",
        },
      ]);
      setInput("");
      return;
    }
    if (lower === "/tools") {
      setItems((prev) => [
        ...prev,
        {
          role: "assistant",
          text:
            "Tools: web_search, web_fetch, calculator, code_exec, shell_exec, browser_*, datetime_now, workspace_*, memory_*, delegate_*, skill_*, http_request, image_gen, vision_describe, schedule_job, jobs_list, profile_*",
        },
      ]);
      setInput("");
      return;
    }
    if (lower === "/model" || lower.startsWith("/model ") || lower === "/provider" || lower.startsWith("/provider ")) {
      setItems((prev) => [
        ...prev,
        {
          role: "assistant",
          text: "Model settings stay on the Models page. This screen is only for assigning work.",
        },
      ]);
      setInput("");
      return;
    }
    if (lower === "/memory" || lower.startsWith("/memory ")) {
      const q = message.slice(7).trim() || "recent";
      setInput("");
      setItems((prev) => [...prev, { role: "user", text: message }]);
      await runAsk(`Use memory_search tool with query "${q}" then summarize the top lessons for me.`);
      return;
    }
    if (lower === "/jobs") {
      setItems((prev) => [
        ...prev,
        {
          role: "assistant",
          text: "Use /cron <natural language> to schedule, e.g. /cron every day remind me to review risk. Or ask: list my jobs.",
        },
      ]);
      setInput("");
      return;
    }
    if (lower.startsWith("/cron ")) {
      const nl = message.slice(6).trim();
      setInput("");
      setItems((prev) => [...prev, { role: "user", text: message }]);
      await runAsk(`Schedule this with the schedule_job tool (natural language): ${nl}`);
      return;
    }
    setInput("");
    setItems((prev) => [...prev, { role: "user", text: message }]);
    await runAsk(message);
  };

  const onFile = async (list: FileList | null) => {
    if (!list?.length) return;
    try {
      const parsed = await Promise.all(Array.from(list).slice(0, 3).map(readFileAsText));
      setFiles(parsed);
    } catch {
      setError("Could not read file as text");
    }
  };

  const onCopy = async (idx: number, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedIdx(idx);
      window.setTimeout(() => setCopiedIdx((cur) => (cur === idx ? null : cur)), 1500);
    } catch {
      setError("Could not copy");
    }
  };

  const onRename = async (session: AgentSessionSummary) => {
    const title = window.prompt("Tên cuộc trò chuyện", session.title);
    if (!title) return;
    try {
      await renameAgentSession(session.sessionId, title, apiKey());
      refreshSessions();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  const onDelete = async (session: AgentSessionSummary) => {
    if (!window.confirm(`Xóa “${session.title}”?`)) return;
    try {
      await deleteAgentSession(session.sessionId, apiKey());
      if (sessionId === session.sessionId) startNewChat();
      refreshSessions();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };

  return (
    <div className={`ask-page ${artifactOpen ? "ask-has-artifact" : ""}`}>
      <ExperienceNav />
      <div className={`ask-layout ${historyOpen ? "ask-history-open" : ""} ${artifactOpen ? "ask-artifact-open" : ""}`}>
        <aside className="ask-history" aria-label="Conversations">
          <div className="ask-history-head">
            <strong>Chats</strong>
            <button type="button" className="btn btn-secondary" onClick={startNewChat}>
              New chat
            </button>
          </div>
          <label className="ask-history-search">
            <span className="sr-only">Search conversations</span>
            <input
              value={sessionQuery}
              onChange={(e) => {
                setSessionQuery(e.target.value);
                refreshSessions(e.target.value);
              }}
              placeholder="Search"
            />
          </label>
          <label className="ask-history-archived">
            <input
              type="checkbox"
              checked={showArchived}
              onChange={(e) => {
                setShowArchived(e.target.checked);
                listAgentSessions(apiKey(), sessionQuery, e.target.checked)
                  .then(setSessions)
                  .catch(() => setSessions([]));
              }}
            />
            Show archived
          </label>
          <ul className="ask-history-list">
            {sortedSessions.length === 0 && <li className="ask-history-empty">No conversations yet.</li>}
            {sortedSessions.map((session) => (
              <li key={session.sessionId}>
                <button
                  type="button"
                  className={session.sessionId === sessionId ? "active" : ""}
                  onClick={() => void openSession(session.sessionId)}
                >
                  <span>
                    {pinnedIds.includes(session.sessionId) ? "Pinned · " : ""}
                    {session.title}
                    {session.folder ? ` · ${session.folder}` : ""}
                  </span>
                  <small>{session.preview}</small>
                </button>
                <div className="ask-history-actions">
                  <button type="button" onClick={() => togglePin(session.sessionId)}>
                    {pinnedIds.includes(session.sessionId) ? "Unpin" : "Pin"}
                  </button>
                  <button type="button" onClick={() => void onRename(session)}>
                    Rename
                  </button>
                  <button type="button" onClick={() => void onDelete(session)}>
                    Delete
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      void organizeAgentSession(session.sessionId, { archived: !session.archived }, apiKey()).then(() => refreshSessions());
                    }}
                  >
                    {session.archived ? "Unarchive" : "Archive"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </aside>

        <div className="ask-shell">
          <header className="ask-header ask-header-simple">
            <div className="ask-header-actions">
              <button
                type="button"
                className="btn btn-secondary ask-history-toggle"
                onClick={() => setHistoryOpen((v) => !v)}
              >
                {historyOpen ? "Hide sidebar" : "Chats"}
              </button>
              {installHint && (
                <button type="button" className="btn btn-secondary ask-install" onClick={onInstall}>
                  Install
                </button>
              )}
              <button type="button" className="btn btn-secondary" onClick={startNewChat}>
                New chat
              </button>
              {artifactOpen && (
                <button type="button" className="btn btn-secondary" onClick={() => setArtifactOpen(false)}>
                  Hide artifact
                </button>
              )}
            </div>
          </header>

          <div className="ask-thread">
            {items.length === 0 && !loading && (
              <div className="ask-empty ask-empty-hero">
                <p className="ask-empty-brand">{BRAND.name}</p>
                <h1>What should we work on?</h1>
                <p className="ask-empty-lead">One clean chat box. Assign a task — NARNA answers with ADQA-checked recommendations.</p>
                <div className="ask-quick-chips" role="list">
                  {QUICK_STARTS.map((chip) => (
                    <button
                      key={chip}
                      type="button"
                      className="ask-quick-chip"
                      onClick={() => {
                        setInput(chip);
                        composerRef.current?.focus();
                      }}
                    >
                      {chip}
                    </button>
                  ))}
                </div>
              </div>
            )}
            {items.map((item, idx) => {
              const artifacts = item.role === "assistant" ? extractAskArtifacts(item.text) : [];
              return (
              <div key={idx} className={`ask-bubble ask-${item.role}`}>
                <div className="ask-bubble-body">
                  {item.role === "assistant" ? <AskMarkdown source={item.text} /> : item.text}
                </div>
                <FileDownloads files={item.meta?.files} apiKey={apiKey()} />
                {artifacts.length > 0 && (
                  <div className="ask-artifact-cards">
                    {artifacts.map((artifact) => (
                      <button
                        key={artifact.id}
                        type="button"
                        className="ask-artifact-card"
                        onClick={() => openArtifact(artifact)}
                      >
                        <strong>{artifact.title}</strong>
                        <span>{artifact.kind}</span>
                      </button>
                    ))}
                  </div>
                )}
                <div className="ask-msg-actions">
                  {item.role === "user" && sessionId && (
                    <button
                      type="button"
                      onClick={() => {
                        const next = window.prompt("Sửa tin nhắn", item.text);
                        if (!next || !sessionId) return;
                        void editAgentMessage(sessionId, idx, next, apiKey())
                          .then(() =>
                            setItems((prev) => prev.map((row, i) => (i === idx ? { ...row, text: next } : row)))
                          )
                          .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                      }}
                    >
                      Sửa
                    </button>
                  )}
                  {item.role === "assistant" && sessionId && (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          void regenerateAgentSession(sessionId, idx, apiKey())
                            .then((regen) => {
                              setItems((prev) => prev.slice(0, Math.max(0, idx - 1)));
                              return runAsk(regen.message);
                            })
                            .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                        }}
                      >
                        Làm lại
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          void branchAgentSession(sessionId, apiKey())
                            .then((session) => {
                              rememberSession(session.sessionId);
                              refreshSessions();
                            })
                            .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                        }}
                      >
                        Tách nhánh
                      </button>
                    </>
                  )}
                  <button type="button" onClick={() => void onCopy(idx, item.text)}>
                    {copiedIdx === idx ? "Copied" : "Copy"}
                  </button>
                </div>
                {item.meta && (
                  <div className="ask-meta">
                    {item.meta.mockMode && (
                      <span className="ask-mock-badge">Mock answer — add a model key for live replies.</span>
                    )}
                    {item.meta.hostedFree && !item.meta.mockMode && (
                      <span className="ask-mock-badge">Hosted free model</span>
                    )}
                    <span className="ask-dqs">
                      ADQA · DQS {item.meta.dqs ?? "—"} · {item.meta.guardian}
                      {item.meta.verdict ? ` · ${item.meta.verdict}` : ""}
                    </span>
                    {item.meta.thinkingRequested && (
                      <AskDisclosure
                        label="Thought process"
                        summary={item.meta.thinkingApplied ? "Provider thinking on" : "Requested"}
                      >
                        <p>
                          {item.meta.thinkingApplied
                            ? "Thinking mode was sent to the provider for this turn."
                            : "Thinking was requested, but this model did not apply a provider thinking mode."}
                        </p>
                        {item.meta.recommendedReason && <p>{item.meta.recommendedReason}</p>}
                      </AskDisclosure>
                    )}
                    {!!item.meta.toolsUsed?.length && (
                      <AskDisclosure
                        label="Used tools"
                        summary={[...new Set(item.meta.toolsUsed.map((t) => t.tool))].join(", ")}
                      >
                        <ul>
                          {item.meta.toolsUsed.map((tool, toolIdx) => (
                            <li key={`${tool.tool}-${toolIdx}`}>
                              <code>{tool.tool}</code>
                            </li>
                          ))}
                        </ul>
                      </AskDisclosure>
                    )}
                    {!!item.meta.sources?.length && (
                      <AskDisclosure
                        label="Sources"
                        summary={`${item.meta.sources.length} source${item.meta.sources.length === 1 ? "" : "s"}`}
                      >
                        <ul>
                          {item.meta.sources.map((source, sourceIdx) => (
                            <li key={`${source.name}-${sourceIdx}`}>
                              {source.type}: {source.name}
                            </li>
                          ))}
                        </ul>
                      </AskDisclosure>
                    )}
                    {(item.meta.pendingApprovals || []).map((pending) => (
                      <span key={pending.approvalId} className="ask-tools">
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => {
                            if (!pending.approvalId) return;
                            void decideApproval(pending.approvalId, "approve", apiKey())
                              .then(() => setError(null))
                              .catch((e) => setError(e instanceof Error ? e.message : String(e)));
                          }}
                        >
                          Approve {pending.approvalId}
                        </button>
                        <button
                          type="button"
                          className="btn btn-secondary"
                          onClick={() => {
                            if (!pending.approvalId) return;
                            void decideApproval(pending.approvalId, "deny", apiKey()).catch((e) =>
                              setError(e instanceof Error ? e.message : String(e))
                            );
                          }}
                        >
                          Deny
                        </button>
                      </span>
                    ))}
                    <div className="ask-feedback">
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={!!item.feedback}
                        onClick={() => onFeedback(idx, "success")}
                      >
                        {item.feedback === "up" ? "Helpful ✓" : "Helpful"}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={!!item.feedback}
                        onClick={() => onFeedback(idx, "fail")}
                      >
                        {item.feedback === "down" ? "Not helpful ✓" : "Not helpful"}
                      </button>
                    </div>
                  </div>
                )}
              </div>
              );
            })}
            {loading && (
              <div className="ask-bubble ask-assistant ask-pending" aria-live="polite">
                {streamText ? <AskMarkdown source={streamText} /> : `${status}…`}
              </div>
            )}
            <div ref={bottomRef} />
          </div>

          {error && (
            <div className="error ask-error">
              {error}{" "}
              {lastUserMessage && !loading && (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    setItems((prev) => [...prev, { role: "user", text: lastUserMessage }]);
                    void runAsk(lastUserMessage);
                  }}
                >
                  Retry
                </button>
              )}{" "}
              {(error.includes("quota") || error.includes("402") || error.includes("fair-use")) && (
                <Link to="/download">Download Desktop free →</Link>
              )}
            </div>
          )}

          {quota.used != null && (
            <p className="ask-quota">
              Turns this period: {quota.used}
              {quota.hard != null ? ` / ${quota.hard}` : ""}
            </p>
          )}

          {timeline.length > 0 && (
            <ol className="ask-timeline" aria-label="Tiến trình">
              {timeline.map((step) => (
                <li key={step}>{step}</li>
              ))}
            </ol>
          )}
          <div
            className="ask-composer"
            onDragOver={(event) => event.preventDefault()}
            onDrop={(event) => {
              event.preventDefault();
              void onFile(event.dataTransfer.files);
            }}
          >
            {files.length > 0 && (
              <div className="ask-files">
                <p>Attached: {files.map((f) => f.name).join(", ")}</p>
                {files.filter((file) => file.preview).map((file) => (
                  <img key={file.name} src={file.preview} alt={file.name} className="ask-image-preview" />
                ))}
              </div>
            )}
            <textarea
              ref={composerRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              placeholder="Message Nana AI…"
              rows={items.length === 0 ? 2 : 3}
              aria-label="Message"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                  e.preventDefault();
                  void onSend();
                }
              }}
            />
            <div className="ask-actions">
              <label className="btn btn-secondary ask-attach">
                Attach
                <input
                  type="file"
                  accept=".txt,.md,.csv,.json,.yaml,.yml,image/png,image/jpeg,image/webp,image/gif"
                  hidden
                  multiple
                  onChange={(e) => onFile(e.target.files)}
                />
              </label>
              <label className="ask-toggle">
                <input type="checkbox" checked={thinkingMode} onChange={(e) => setThinkingMode(e.target.checked)} />
                Thinking
              </label>
              <select value={skillId} onChange={(e) => setSkillId(e.target.value)} aria-label="Agent">
                <option value="">Default agent</option>
                {skills.map((skill) => (
                  <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>
                ))}
              </select>
              <select value={askMode} onChange={(e) => setAskMode(e.target.value)} aria-label="Mode">
                <option value="auto">Auto</option>
                <option value="cheap">Fast</option>
                <option value="quality">Quality</option>
                <option value="critical">Critical</option>
              </select>
              <input
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                placeholder="Model"
                aria-label="Model"
                className="ask-model-input"
              />
              {loading ? (
                <button
                  type="button"
                  className="btn btn-secondary"
                  onClick={() => {
                    const turnId = turnRef.current;
                    if (turnId) void cancelAskTurn(turnId, apiKey()).catch(() => undefined);
                    abortRef.current?.abort();
                  }}
                >
                  Stop generating
                </button>
              ) : (
                <button type="button" className="btn btn-primary" onClick={() => void onSend()}>
                  Send
                </button>
              )}
            </div>
          </div>
        </div>
        <AskArtifactPanel
          artifact={activeArtifact}
          open={artifactOpen}
          width={artifactWidth}
          onWidthChange={setArtifactWidth}
          onClose={() => setArtifactOpen(false)}
          onExportPptx={exportArtifactPptx}
        />
      </div>
    </div>
  );
}

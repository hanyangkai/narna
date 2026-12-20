import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  askNarna,
  cancelAskTurn,
  branchAgentSession,
  decideApproval,
  deleteAgentSession,
  editAgentMessage,
  getAgentSession,
  listAgentSessions,
  listAgentSkills,
  recordAgentOutcome,
  regenerateAgentSession,
  organizeAgentSession,
  renameAgentSession,
  type AgentAskResponse,
  type AgentSessionSummary,
} from "../api";
import { AskMarkdown } from "../components/AskMarkdown";
import ExperienceNav from "../components/ExperienceNav";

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
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const composerRef = useRef<HTMLTextAreaElement | null>(null);
  const deferredPrompt = useRef<{ prompt: () => Promise<void> } | null>(null);
  const abortRef = useRef<AbortController | null>(null);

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
    <div className="ask-page">
      <ExperienceNav />
      <div className={`ask-layout ${historyOpen ? "ask-history-open" : ""}`}>
        <aside className="ask-history" aria-label="Conversations">
          <div className="ask-history-head">
            <strong>Lịch sử</strong>
            <button type="button" className="btn btn-secondary" onClick={startNewChat}>
              Mới
            </button>
          </div>
          <label className="ask-history-search">
            <span className="sr-only">Tìm cuộc trò chuyện</span>
            <input
              value={sessionQuery}
              onChange={(e) => {
                setSessionQuery(e.target.value);
                refreshSessions(e.target.value);
              }}
              placeholder="Tìm"
            />
          </label>
          <label>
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
            Hiện đã lưu trữ
          </label>
          <ul className="ask-history-list">
            {sessions.length === 0 && <li className="ask-history-empty">Chưa có cuộc trò chuyện.</li>}
            {sessions.map((session) => (
              <li key={session.sessionId}>
                <button
                  type="button"
                  className={session.sessionId === sessionId ? "active" : ""}
                  onClick={() => void openSession(session.sessionId)}
                >
                  <span>{session.title}{session.folder ? ` · ${session.folder}` : ""}</span>
                  <small>{session.preview}</small>
                </button>
                <div className="ask-history-actions">
                  <button type="button" onClick={() => void onRename(session)}>
                    Đổi tên
                  </button>
                  <button type="button" onClick={() => void onDelete(session)}>
                    Xóa
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      const folder = window.prompt("Thư mục", session.folder || "");
                      if (folder == null) return;
                      void organizeAgentSession(session.sessionId, { folder }, apiKey()).then(() => refreshSessions());
                    }}
                  >
                    Thư mục
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      void organizeAgentSession(session.sessionId, { archived: !session.archived }, apiKey()).then(() => refreshSessions());
                    }}
                  >
                    {session.archived ? "Bỏ lưu trữ" : "Lưu trữ"}
                  </button>
                </div>
              </li>
            ))}
          </ul>
        </aside>

        <div className="ask-shell">
          <header className="ask-header ask-header-simple">
            <h1>Giao việc</h1>
            <p>Viết việc cần làm. NARNA nhận việc và trả lời tại đây.</p>
            <div className="ask-header-actions">
              <button
                type="button"
                className="btn btn-secondary ask-history-toggle"
                onClick={() => setHistoryOpen((v) => !v)}
              >
                {historyOpen ? "Ẩn lịch sử" : "Lịch sử"}
              </button>
              {installHint && (
                <button type="button" className="btn btn-secondary ask-install" onClick={onInstall}>
                  Cài trên điện thoại
                </button>
              )}
              <button type="button" className="btn btn-secondary" onClick={startNewChat}>
                Việc mới
              </button>
            </div>
          </header>

          <div className="ask-thread">
            {items.length === 0 && (
              <div className="ask-empty">
                <p>Chỉ cần một ô chat. Gõ việc, rồi bấm Giao việc.</p>
              </div>
            )}
            {items.map((item, idx) => (
              <div key={idx} className={`ask-bubble ask-${item.role}`}>
                <div className="ask-bubble-body">
                  {item.role === "assistant" ? <AskMarkdown source={item.text} /> : item.text}
                </div>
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
                      <span className="ask-mock-badge">
                        Chưa kết nối mô hình trực tiếp. Đây là câu trả lời thử.
                      </span>
                    )}
                    {item.meta.hostedFree && !item.meta.mockMode && (
                      <span className="ask-mock-badge">Đang dùng mô hình miễn phí trên máy chủ.</span>
                    )}
                    <span className="ask-dqs">
                      Verified by ADQA · DQS {item.meta.dqs ?? "—"} · {item.meta.guardian}
                      {item.meta.verdict ? ` · ${item.meta.verdict}` : ""}
                    </span>
                    {item.meta.traceId && (
                      <span className="ask-tools mono">Trace: {item.meta.traceId}</span>
                    )}
                    {!!item.meta.sources?.length && (
                      <span className="ask-tools">
                        Nguồn: {item.meta.sources.map((source) => source.name).filter(Boolean).join(", ")}
                      </span>
                    )}
                    {item.meta.usage && (
                      <span className="ask-tools">
                        Token: {item.meta.usage.promptTokens ?? 0} vào · {item.meta.usage.completionTokens ?? 0} ra
                        {item.meta.latencyMs != null ? ` · ${item.meta.latencyMs} ms` : ""}
                      </span>
                    )}
                    {item.meta.contextTrimmed && (
                      <span className="ask-tools">Ngữ cảnh dài đã được rút gọn trước khi gửi mô hình.</span>
                    )}
                    {item.meta.thinkingRequested && (
                      <span className="ask-tools">
                        {item.meta.thinkingApplied
                          ? "Đã gửi yêu cầu suy nghĩ tới nhà cung cấp."
                          : "Đã yêu cầu suy nghĩ. Mô hình hiện tại không chạy chế độ suy luận của nhà cung cấp."}
                      </span>
                    )}
                    {item.meta.structuredValid === false && (
                      <span className="ask-tools">Câu trả lời JSON chưa hợp lệ, đã giữ nguyên văn bản.</span>
                    )}
                    {item.meta.recommendedReason && (
                      <span className="ask-tools">{item.meta.recommendedReason}</span>
                    )}
                    {!!item.meta.toolsUsed?.length && (
                      <span className="ask-tools">
                        Tools: {[...new Set(item.meta.toolsUsed.map((t) => t.tool))].join(", ")}
                      </span>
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
                          Duyệt {pending.approvalId}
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
                          Từ chối
                        </button>
                      </span>
                    ))}
                    {item.meta.skillSaved?.name && (
                      <span className="ask-skill">Saved skill: {item.meta.skillSaved.name}</span>
                    )}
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
            ))}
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
              placeholder="Việc cần làm…"
              rows={3}
              aria-label="Việc cần làm"
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing && e.keyCode !== 229) {
                  e.preventDefault();
                  void onSend();
                }
              }}
            />
            <div className="ask-actions">
              <select value={skillId} onChange={(e) => setSkillId(e.target.value)} aria-label="Agent">
                <option value="">Agent mặc định</option>
                {skills.map((skill) => (
                  <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>
                ))}
              </select>
              <select value={askMode} onChange={(e) => setAskMode(e.target.value)} aria-label="Chế độ">
                <option value="auto">Tự chọn</option>
                <option value="cheap">Nhanh</option>
                <option value="quality">Chất lượng</option>
                <option value="critical">Kiểm tra kỹ</option>
              </select>
              <label>
                <input type="checkbox" checked={jsonMode} onChange={(e) => setJsonMode(e.target.checked)} />
                JSON
              </label>
              <label>
                <input type="checkbox" checked={thinkingMode} onChange={(e) => setThinkingMode(e.target.checked)} />
                Suy nghĩ
              </label>
              <input
                value={llmModel}
                onChange={(e) => setLlmModel(e.target.value)}
                placeholder="Model"
                aria-label="Model"
              />
              <button
                type="button"
                className="btn btn-secondary"
                onClick={() => {
                  const Speech = (window as unknown as { webkitSpeechRecognition?: new () => { lang: string; start: () => void; onresult: ((event: { results: Array<Array<{ transcript: string }>> }) => void) | null } }).webkitSpeechRecognition
                    || (window as unknown as { SpeechRecognition?: new () => { lang: string; start: () => void; onresult: ((event: { results: Array<Array<{ transcript: string }>> }) => void) | null } }).SpeechRecognition;
                  if (!Speech) {
                    setError("Trình duyệt này chưa hỗ trợ nhập bằng giọng nói.");
                    return;
                  }
                  const recognition = new Speech();
                  recognition.lang = "vi-VN";
                  recognition.onresult = (event) => {
                    const said = event.results[0]?.[0]?.transcript || "";
                    if (said) setInput((prev) => `${prev} ${said}`.trim());
                  };
                  recognition.start();
                }}
              >
                Nói
              </button>
              <label className="btn btn-secondary ask-attach">
                Đính kèm
                <input
                  type="file"
                  accept=".txt,.md,.csv,.json,.yaml,.yml,image/png,image/jpeg,image/webp,image/gif"
                  hidden
                  multiple
                  onChange={(e) => onFile(e.target.files)}
                />
              </label>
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
                  Dừng
                </button>
              ) : (
                <button type="button" className="btn btn-primary" onClick={() => void onSend()}>
                  Giao việc
                </button>
              )}
            </div>
          </div>
          <aside className="ask-context" aria-label="Ngữ cảnh">
            <strong>Ngữ cảnh lượt gần nhất</strong>
            {(() => {
              const last = items.filter((item) => item.role === "assistant").slice(-1)[0]?.meta;
              const sources = (last?.sources || []).map((source) => `${source.type}: ${source.name}`).filter(Boolean);
              const tools = [...new Set((last?.toolsUsed || []).map((tool) => tool.tool))];
              const approvals = (last?.pendingApprovals || []).map((item) => item.approvalId).filter(Boolean);
              return (
                <>
                  <p>{sources.join(", ") || "Chưa có nguồn."}</p>
                  <p>Công cụ: {tools.join(", ") || "không"}</p>
                  <p>Duyệt: {approvals.join(", ") || "không"}</p>
                  {last?.latencyMs != null && <p>{last.latencyMs} ms</p>}
                </>
              );
            })()}
          </aside>
        </div>
      </div>
    </div>
  );
}

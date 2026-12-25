import { useEffect, useRef, useState } from "react";
import {
  askNarna,
  createCompanyObjective,
  decideApproval,
  delegateCompanyObjective,
  fetchCompany,
  getAgentSession,
  installAgentTemplate,
  listAgentSessions,
  listAgentSkills,
  listCompanies,
  uploadKnowledgeFile,
  type AgentAskResponse,
  type AgentSessionSummary,
  type CompanySnapshot,
} from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import { FileDownloads } from "../../components/FileDownloads";
import { errMsg, Notice } from "./ui";

type Goto = (tab: string, extra?: Record<string, string>) => void;

type ChatItem = {
  role: "user" | "assistant";
  text: string;
  meta?: AgentAskResponse;
};

type Execution = {
  company: CompanySnapshot;
  progress: string[];
  status: string;
};

const SESSION_KEY = "narna_shop_chat_session";
const STARTERS = [
  { label: "AI CEO", detail: "Dựng và giao việc cho công ty AI", prompt: "Hãy nghiên cứu thị trường và xây dựng chiến lược tăng trưởng 90 ngày.", path: "company" as const },
  { label: "Thuê agent", detail: "Chọn chuyên gia phù hợp", prompt: "", path: "helpers" as const },
  { label: "Research", detail: "Phân tích thị trường và dữ liệu", prompt: "Nghiên cứu đối thủ và thị trường giúp tôi.", path: "chat" as const },
  { label: "Tăng trưởng", detail: "Marketing, bán hàng, thương mại", prompt: "Lập kế hoạch marketing và bán hàng cho shop của tôi.", path: "chat" as const },
];

function apiKey(): string | undefined {
  return localStorage.getItem("uap_api_key") || undefined;
}

function readFile(file: File): Promise<{ name: string; text: string }> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(reader.error);
    reader.onload = () => resolve({ name: file.name, text: String(reader.result || "").slice(0, 12000) });
    reader.readAsText(file);
  });
}

function workLike(text: string): boolean {
  const value = text.trim();
  return value.length >= 40 || /nghiên cứu|chiến lược|kế hoạch|marketing|đối thủ|90 ngày/i.test(value);
}

export function WorkspaceChat({ goto }: { goto: Goto }) {
  const [sessions, setSessions] = useState<AgentSessionSummary[]>([]);
  const [sessionId, setSessionId] = useState<string | undefined>(() => localStorage.getItem(SESSION_KEY) || undefined);
  const [items, setItems] = useState<ChatItem[]>([]);
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<Array<{ name: string; text: string }>>([]);
  const [skills, setSkills] = useState<Array<{ skillId: string; name: string }>>([]);
  const [skillId, setSkillId] = useState("");
  const [mode, setMode] = useState(() => localStorage.getItem("narna_ask_mode") || "auto");
  const [model, setModel] = useState(() => localStorage.getItem("narna_llm_model") || "");
  const [companies, setCompanies] = useState<CompanySnapshot[]>([]);
  const [pending, setPending] = useState<string | null>(null);
  const [execution, setExecution] = useState<Execution | null>(null);
  const [streamText, setStreamText] = useState("");
  const [status, setStatus] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const logRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);

  const refreshSessions = () => {
    listAgentSessions(apiKey())
      .then((rows) => setSessions(rows.filter((session) => session.channel !== "company-ceo")))
      .catch(() => setSessions([]));
  };

  useEffect(() => {
    refreshSessions();
    listAgentSkills(apiKey()).then(setSkills).catch(() => setSkills([]));
    listCompanies(apiKey()).then(setCompanies).catch(() => setCompanies([]));
    if (sessionStorage.getItem("narna_new_chat") === "1") {
      sessionStorage.removeItem("narna_new_chat");
      remember(undefined);
      setItems([]);
    }
    const onNew = () => startNew();
    window.addEventListener("narna-new-chat", onNew);
    return () => window.removeEventListener("narna-new-chat", onNew);
  }, []);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    getAgentSession(sessionId, apiKey())
      .then((session) => {
        if (cancelled) return;
        setItems((session.messages || [])
          .filter((message) => message.role === "user" || message.role === "assistant")
          .map((message) => ({
            role: message.role === "user" ? "user" : "assistant",
            text: message.content || "",
          })));
      })
      .catch(() => undefined);
    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  useEffect(() => {
    if (items.length === 0 && !pending && !streamText && !execution) {
      logRef.current?.scrollTo({ top: 0 });
      return;
    }
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }, [items, pending, streamText, execution]);

  const remember = (id?: string) => {
    setSessionId(id);
    if (id) localStorage.setItem(SESSION_KEY, id);
    else localStorage.removeItem(SESSION_KEY);
  };

  const startNew = () => {
    sessionStorage.removeItem("narna_new_chat");
    abortRef.current?.abort();
    remember(undefined);
    setItems([]);
    setPending(null);
    setExecution(null);
    setStreamText("");
    setError(null);
  };

  const openSession = (id: string) => {
    setPending(null);
    setExecution(null);
    remember(id);
  };

  const onFiles = async (list: FileList | null) => {
    if (!list?.length) return;
    try {
      const next = await Promise.all([...list].map(readFile));
      setFiles((prev) => [...prev, ...next]);
      for (const file of next) {
        await uploadKnowledgeFile({ filename: file.name, text: file.text, visibility: "private" }, apiKey()).catch(() => undefined);
      }
    } catch (e) {
      setError(errMsg(e));
    }
  };

  const runChat = async (message: string, chosenSkill?: string) => {
    setBusy(true);
    setError(null);
    setPending(null);
    setExecution(null);
    setItems((prev) => [...prev, { role: "user", text: message }]);
    setInput("");
    setStreamText("");
    setStatus("Đang đọc việc");
    const controller = new AbortController();
    abortRef.current = controller;
    const llmApiKey = localStorage.getItem("narna_llm_key") || "";
    try {
      localStorage.setItem("narna_ask_mode", mode);
      if (model) localStorage.setItem("narna_llm_model", model);
      const resp = await askNarna(message, {
        apiKey: apiKey(),
        sessionId,
        files,
        mode,
        skillId: chosenSkill || skillId || undefined,
        llmApiKey: llmApiKey || undefined,
        llmProvider: localStorage.getItem("narna_llm_provider") || undefined,
        llmModel: llmApiKey && model ? model : undefined,
        signal: controller.signal,
        onStatus: (phase) => setStatus(phase === "reason" ? "Đang làm" : "Đang đọc việc"),
        onToken: (text) => setStreamText((prev) => prev + text),
      });
      remember(resp.sessionId);
      setFiles([]);
      setStreamText("");
      setItems((prev) => [...prev, { role: "assistant", text: resp.answer, meta: resp }]);
      refreshSessions();
    } catch (e) {
      if (!(controller.signal.aborted || (e instanceof DOMException && e.name === "AbortError"))) {
        setError(errMsg(e));
      }
    } finally {
      setBusy(false);
      setStatus("");
    }
  };

  const runAgent = async (message: string) => {
    let chosen = skillId;
    if (!chosen) {
      const templates = skills[0];
      if (templates) chosen = templates.skillId;
    }
    if (!chosen) {
      try {
        const installed = await installAgentTemplate("research-analyst", apiKey());
        chosen = installed.skill.skillId;
        const next = await listAgentSkills(apiKey());
        setSkills(next);
        setSkillId(chosen);
      } catch (e) {
        setError(errMsg(e));
        goto("helpers");
        return;
      }
    }
    await runChat(message, chosen);
  };

  const pollExecution = async (companyId: string, _runId?: string | null) => {
    for (let i = 0; i < 40; i += 1) {
      const company = await fetchCompany(companyId, apiKey());
      const status = company.delegations?.[0]?.status || "delegated";
      const progress = (company.tasks || []).map((task) => `${task.title}: ${task.status}`);
      setExecution({ company, progress, status });
      if (status === "completed" || status === "blocked" || status === "failed") return;
      await new Promise((resolve) => window.setTimeout(resolve, 1500));
    }
  };

  const runCompany = async (message: string) => {
    setBusy(true);
    setError(null);
    setPending(null);
    setItems((prev) => [...prev, { role: "user", text: message }]);
    setInput("");
    try {
      let company = companies[0];
      if (!company) {
        const listed = await listCompanies(apiKey());
        setCompanies(listed);
        company = listed[0];
      }
      if (!company) {
        setItems((prev) => [...prev, { role: "assistant", text: "Chưa có công ty AI. Hãy thuê hoặc dựng công ty trước khi giao việc cho AI CEO." }]);
        goto("company");
        return;
      }
      const objective = await createCompanyObjective(company.companyId, { title: message.slice(0, 160), detail: message }, apiKey());
      const delegated = await delegateCompanyObjective(
        company.companyId,
        { objectiveId: objective.objectiveId, runWorkforce: true },
        apiKey(),
      );
      setExecution({ company: delegated.company, progress: [], status: "delegated" });
      setItems((prev) => [...prev, {
        role: "assistant",
        text: `AI CEO đã nhận việc và giao cho ${delegated.company.departments.length} phòng ban.`,
      }]);
      await pollExecution(company.companyId);
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setBusy(false);
    }
  };

  const submit = (path: "chat" | "agent" | "company" | "ask") => {
    const message = (pending || input).trim();
    if (!message || busy) return;
    if (path === "ask" && workLike(message)) {
      setPending(message);
      setInput("");
      return;
    }
    if (path === "agent") void runAgent(message);
    else if (path === "company") void runCompany(message);
    else void runChat(message);
  };

  return (
    <div className="shop-workspace">
      <aside className="shop-workspace-recent" aria-label="Recent chats">
        <button type="button" className="btn btn-primary" onClick={startNew}>Chat mới</button>
        <p className="shop-workspace-recent-label">Recent chats</p>
        {sessions.length === 0 && <p className="shop-muted">Chưa có hội thoại.</p>}
        <ul>
          {sessions.map((session) => (
            <li key={session.sessionId}>
              <button
                type="button"
                className={session.sessionId === sessionId ? "active" : ""}
                onClick={() => openSession(session.sessionId)}
              >
                <strong>{session.title || "Chat"}</strong>
                <span>{session.preview}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <section className="shop-workspace-main">
        <div className="shop-workspace-log" ref={logRef}>
          {items.length === 0 && !pending && !execution && (
            <div className="shop-workspace-empty">
              <h1>What can we build today?</h1>
              <p>Your AI workspace. Your agents. Your company.</p>
              <div className="shop-workspace-starters">
                {STARTERS.map((starter) => (
                  <button
                    key={starter.label}
                    type="button"
                    onClick={() => {
                      if (starter.path === "helpers") goto("helpers");
                      else if (starter.prompt) setInput(starter.prompt);
                    }}
                  >
                    <strong>{starter.label}</strong>
                    <span>{starter.detail}</span>
                  </button>
                ))}
              </div>
            </div>
          )}
          {items.map((item, index) => (
            <article key={`${item.role}-${index}`} className={`shop-workspace-msg shop-workspace-${item.role}`}>
              {item.role === "assistant" ? <AskMarkdown source={item.text} /> : <p>{item.text}</p>}
              <FileDownloads files={item.meta?.files} apiKey={apiKey()} />
              {item.meta?.mockMode && <small>Chưa kết nối mô hình trực tiếp. Đây là câu trả lời thử.</small>}
              {(item.meta?.pendingApprovals || []).map((approval) => (
                <div key={approval.approvalId} className="shop-workspace-approve">
                  <span>Cần duyệt {approval.approvalId}</span>
                  <button type="button" onClick={() => approval.approvalId && void decideApproval(approval.approvalId, "approve", apiKey()).then((result) => {
                    const answer = result.ask?.answer || result.run?.answer;
                    if (answer) setItems((prev) => [...prev, { role: "assistant", text: answer, meta: result.ask as AgentAskResponse | undefined }]);
                  })}>Duyệt</button>
                  <button type="button" onClick={() => approval.approvalId && void decideApproval(approval.approvalId, "deny", apiKey()).then((result) => {
                    const answer = result.ask?.answer || result.run?.answer;
                    if (answer) setItems((prev) => [...prev, { role: "assistant", text: answer }]);
                  })}>Từ chối</button>
                </div>
              ))}
            </article>
          ))}
          {pending && (
            <div className="shop-workspace-choice">
              <p>{pending}</p>
              <strong>NARNA nên làm việc này thế nào?</strong>
              <div>
                <button type="button" className="btn btn-primary" onClick={() => submit("chat")}>Chat AI</button>
                <button type="button" className="btn btn-secondary" onClick={() => submit("agent")}>Giao cho Agent</button>
                <button type="button" className="btn btn-secondary" onClick={() => submit("company")}>Giao cho AI Company</button>
              </div>
            </div>
          )}
          {streamText && <article className="shop-workspace-msg shop-workspace-assistant"><AskMarkdown source={streamText} /></article>}
          {status && <p className="shop-muted" aria-live="polite">{status}</p>}
          {execution && (
            <div className="shop-workspace-exec">
              <h2>{execution.company.name}</h2>
              <p className="shop-muted">
                {execution.company.departments.length} phòng ban · {execution.company.openTaskCount ?? execution.company.tasks?.length ?? 0} việc · trạng thái {execution.status}
                {execution.company.costs?.estimatedUsd != null ? ` · chi phí ${execution.company.costs.estimatedUsd}` : ""}
              </p>
              <ul>
                {(execution.company.tasks || []).slice(0, 8).map((task) => (
                  <li key={task.taskId}>{task.title} · {task.status}</li>
                ))}
              </ul>
              {execution.progress.map((line) => <p key={line}>{line}</p>)}
              {(execution.company.pendingApprovals || []).map((approval) => (
                <div key={approval.approvalId} className="shop-workspace-approve">
                  <span>Chờ duyệt {approval.tool || approval.approvalId}</span>
                  <button type="button" onClick={() => void decideApproval(approval.approvalId, "approve", apiKey()).then(() => pollExecution(execution.company.companyId))}>Duyệt</button>
                  <button type="button" onClick={() => void decideApproval(approval.approvalId, "deny", apiKey())}>Từ chối</button>
                </div>
              ))}
              <button type="button" className="btn btn-secondary" onClick={() => goto("company_command", { id: execution.company.companyId })}>
                Mở trung tâm điều hành
              </button>
            </div>
          )}
        </div>

        {error && <Notice kind="error">{error}</Notice>}
        {files.length > 0 && <p className="shop-muted">Đã đính kèm: {files.map((file) => file.name).join(", ")}</p>}

        <form
          className="shop-workspace-composer"
          onSubmit={(event) => {
            event.preventDefault();
            submit("ask");
          }}
        >
          <textarea
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="Ask NARNA anything..."
            rows={3}
            aria-label="Ask NARNA"
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                submit("ask");
              }
            }}
          />
          <div className="shop-workspace-bar">
            <label className="btn btn-secondary">
              File
              <input type="file" hidden multiple accept=".txt,.md,.csv,.json,.yaml,.yml" onChange={(event) => void onFiles(event.target.files)} />
            </label>
            <select aria-label="Agent" value={skillId} onChange={(event) => setSkillId(event.target.value)}>
              <option value="">Auto</option>
              {skills.map((skill) => <option key={skill.skillId} value={skill.skillId}>{skill.name}</option>)}
            </select>
            <select aria-label="Mode" value={mode} onChange={(event) => setMode(event.target.value)}>
              <option value="auto">Auto</option>
              <option value="cheap">Fast</option>
              <option value="quality">Quality</option>
              <option value="critical">Critical</option>
            </select>
            <input aria-label="Model" value={model} onChange={(event) => setModel(event.target.value)} placeholder="Model" />
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => submit("agent")}>Agent</button>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => submit("company")}>AI Company</button>
            <button type="submit" className="btn btn-primary" disabled={busy || !input.trim()}>Gửi</button>
          </div>
        </form>
      </section>
    </div>
  );
}

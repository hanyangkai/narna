import { RateLimitError } from "../api";
import { en } from "../i18n/en";
import { vi } from "../i18n/vi";

const API_BASE = import.meta.env.VITE_API_URL || "";

/** The words of a file sent in chat. docId is its private copy in Knowledge, so that the next question can go back to it. */
export type ChatFile = { name: string; text: string; docId?: string };

export const MAX_CHAT_FILES = 5;
export const MAX_BYTES = 10_000_000;
const PLAIN = /\.(txt|md|csv|json|ya?ml)$/i;
export const CHAT_FILE_TYPES = ".pdf,.docx,.xlsx,.xlsm,.pptx,.png,.jpg,.jpeg,.webp,.csv,.tsv,.txt,.md,.json,.yaml,.yml,.html";

const words = () => (document.documentElement.lang === "vi" ? vi : en);

/** The server answers with a few fixed reasons. Each one tells the person what to do. */
export function fileProblem(reason: string): string {
  const w = words();
  if (/too large/.test(reason)) return w["attach.tooLarge"];
  if (/old or locked|password/.test(reason)) return w["attach.oldOrLocked"];
  if (/unknown kind|supported files/.test(reason)) return w["attach.unknownKind"];
  if (/no text|only pictures/.test(reason)) return w["attach.noText"];
  if (/pictures cannot be read/.test(reason)) return w["attach.noPictures"];
  if (/model is busy/.test(reason)) return w["attach.busy"];
  if (/limit exceeded|quota exceeded/.test(reason)) return w["attach.limit"];
  return w["attach.unreadable"];
}

export async function readChatFile(file: File, apiKey: string): Promise<ChatFile> {
  const say = (reason: string) => new Error(`${file.name}: ${fileProblem(reason)}`);
  if (file.size > MAX_BYTES) throw say("too large");
  if (!apiKey) {
    if (!PLAIN.test(file.name)) throw new Error(`${file.name}: ${words()["attach.signIn"]}`);
    return { name: file.name, text: (await file.text()).slice(0, 12000) };
  }
  const res = await fetch(`${API_BASE}/v1/agent/files/read`, {
    method: "POST",
    headers: { Authorization: `Bearer ${apiKey}`, "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(file.name.slice(-160)) },
    body: file,
  });
  if (res.status === 429) throw new RateLimitError((Number(res.headers.get("Retry-After")) || 60) * 1000);
  const out = (await res.json().catch(() => ({}))) as { ok?: boolean; file?: ChatFile; detail?: unknown; error?: string };
  // A slow answer starts as 200 and says inside when it failed.
  if (!res.ok || !out.file) throw say(String(typeof out.detail === "string" ? out.detail : out.error || ""));
  return out.file;
}

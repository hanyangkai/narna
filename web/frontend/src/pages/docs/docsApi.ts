import { type AccessRole, RateLimitError } from "../../api";

const API_BASE = import.meta.env.VITE_API_URL || "";

export type DocKind = "doc" | "sheet";
export type LiveDoc = { id: string; kind: DocKind; title: string; rev: number; trashed: boolean; role: AccessRole; from?: string; createdAt: string; updatedAt: string; content?: string };
export type OpenDoc = LiveDoc & { content: string };
export type DocVersion = { id: number; reason: "auto" | "ask" | "restore" | "conflict" | "named"; name: string; at: string };
export type SheetChanges = { sheet: string; note: string; title?: string; cells: Record<string, { v: string; f?: string; b?: 1 }> };
export type AskBody = { instruction: string; mode?: "part" | "insert" | "all"; selection?: string; before?: string; sheet?: string };

export const canEdit = (doc: LiveDoc) => doc.role === "owner" || doc.role === "edit";

/** The server's reason, with the current state when somebody else saved first. */
export class DocError extends Error {
  constructor(public status: number, message: string, public doc?: OpenDoc) {
    super(message);
  }
}

async function call(path: string, apiKey: string, init?: { method?: string; body?: unknown; file?: File }): Promise<Response> {
  const res = await fetch(`${API_BASE}/v1/docs${path}`, {
    method: init?.method || (init?.body || init?.file ? "POST" : "GET"),
    headers: { Authorization: `Bearer ${apiKey}`, ...(init?.file ? { "Content-Type": "application/octet-stream", "X-File-Name": encodeURIComponent(init.file.name.slice(-200)) } : init?.body ? { "Content-Type": "application/json" } : {}) },
    body: init?.file ?? (init?.body ? JSON.stringify(init.body) : undefined),
  });
  if (res.ok) return res;
  if (res.status === 429) throw new RateLimitError((Number(res.headers.get("Retry-After")) || 60) * 1000);
  const detail = ((await res.json().catch(() => ({}))) as { detail?: string | { message?: string; doc?: OpenDoc } }).detail;
  throw typeof detail === "object" && detail ? new DocError(res.status, detail.message || "", detail.doc) : new DocError(res.status, String(detail || ""));
}

const one = async <T extends LiveDoc = OpenDoc>(work: Promise<Response>) => ((await (await work).json()) as { doc: T }).doc;
const at = (id: string) => `/${encodeURIComponent(id)}`;

export const listDocs = async (apiKey: string, trash = false) => ((await (await call(trash ? "?trash=true" : "", apiKey)).json()) as { docs: LiveDoc[] }).docs;
export const createDoc = (apiKey: string, body: { kind?: DocKind; title?: string; copyOf?: string; artifactId?: string }) => one(call("", apiKey, { body }));
/** What a file held that the document or sheet does not: pictures, rows, and formulas kept as their result. */
export type LeftOut = { pictures: number; rows: number; values: number };
export const FILE_TYPES = ".docx,.xlsx,.xlsm,.csv,.tsv,.md,.txt";
export const FILE_LIMIT = 10_000_000;
export async function importDoc(apiKey: string, file: File) {
  if (file.size > FILE_LIMIT) throw new DocError(413, "the file is too large");
  return (await (await call("/import", apiKey, { file })).json()) as { doc: OpenDoc; left: LeftOut };
}
export const openDoc = (apiKey: string, id: string) => one(call(at(id), apiKey));
/** The content comes only when it is newer than rev. */
export const checkDoc = (apiKey: string, id: string, rev: number) => one<LiveDoc>(call(`${at(id)}?rev=${rev}`, apiKey));
export const saveDoc = (apiKey: string, id: string, body: { content?: string; rev?: number; keep?: "ask" | "conflict"; title?: string; trashed?: boolean }) => one<LiveDoc>(call(at(id), apiKey, { method: "PATCH", body }));
export const removeDoc = (apiKey: string, id: string) => call(at(id), apiKey, { method: "DELETE" });

export const listVersions = async (apiKey: string, id: string) => ((await (await call(`${at(id)}/versions`, apiKey)).json()) as { versions: DocVersion[] }).versions;
export const nameVersion = (apiKey: string, id: string, name: string) => call(`${at(id)}/versions`, apiKey, { body: { name } });
export const openVersion = async (apiKey: string, id: string, version: number) => ((await (await call(`${at(id)}/versions/${version}`, apiKey)).json()) as { version: DocVersion & { content: string } }).version;
export const restoreVersion = (apiKey: string, id: string, version: number) => one(call(`${at(id)}/versions/${version}/restore`, apiKey, { method: "POST" }));

export async function askDoc(apiKey: string, id: string, body: AskBody): Promise<{ text?: string; changes?: SheetChanges }> {
  const out = (await (await call(`${at(id)}/ask`, apiKey, { body })).json()) as { ok: boolean; status?: number; error?: string; text?: string; changes?: SheetChanges };
  // A slow answer starts as 200 and says inside when it failed.
  if (!out.ok) throw new DocError(out.status || 502, out.error || "");
  return out;
}

export function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000); // Safari reads the address after the click returns
}

export async function downloadDoc(apiKey: string, doc: { id: string; title: string }, format: string, values?: unknown) {
  const res = await call(`${at(doc.id)}/export`, apiKey, { body: { format, values } });
  saveBlob(await res.blob(), `${doc.title.replace(/[\\/:*?"<>|]/g, " ").trim() || "NARNA"}.${format}`);
}

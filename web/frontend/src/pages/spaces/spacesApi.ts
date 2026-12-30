import { API_BASE } from "../shop/shopApi";
import type { SharedApp } from "../../api";

export type Space = { id: string; title: string; icon: string; pinned: boolean; team: boolean; mine: boolean; updatedAt: string; /** Someone outside the workspace can open it. */ outside: boolean; app: SharedApp };
export type OpenSpace = { space: Space; frame: string; sessionId: string };
export type SpaceRef = { id: string; title: string; icon: string };

async function call(path: string, key: string, method = "GET", body?: unknown): Promise<Response> {
  const raw = body instanceof Blob;
  const res = await fetch(`${API_BASE}/v1/spaces${path}`, {
    method,
    headers: { Authorization: `Bearer ${key}`, ...(body === undefined ? {} : { "Content-Type": raw ? "image/jpeg" : "application/json" }) },
    body: body === undefined ? undefined : raw ? body : JSON.stringify(body),
  });
  if (res.ok) return res;
  const detail = await res.json().then((found) => found?.detail, () => null);
  throw new Error(typeof detail === "string" ? detail : `failed ${res.status}`);
}

const at = (id: string) => `/${encodeURIComponent(id)}`;

export const listSpaces = async (key: string): Promise<Space[]> => (await (await call("", key)).json()).spaces;
export const makeSpace = async (from: { artifactId: string } | { copyOf: string }, key: string): Promise<Space> => (await (await call("", key, "POST", from)).json()).space;
export const openSpace = async (id: string, key: string): Promise<OpenSpace> => (await call(at(id), key)).json();
export const spaceChat = async (id: string, key: string): Promise<string> => (await (await call(`${at(id)}/chat`, key, "POST")).json()).sessionId;
export const changeSpace = async (id: string, change: Partial<Pick<Space, "title" | "icon" | "pinned" | "team">>, key: string): Promise<Space> =>
  (await (await call(at(id), key, "PATCH", change)).json()).space;
export const removeSpace = async (id: string, key: string): Promise<void> => { await call(at(id), key, "DELETE"); };

/** What the code of a page may ask for. Everything else is refused here, before it reaches the server. */
export async function pageCall(id: string, key: string, op: string, name: string, value: unknown): Promise<unknown> {
  const rows = `${at(id)}/data/${encodeURIComponent(name)}`;
  if (op === "list") return (await (await call(rows, key)).json()).rows;
  if (op === "add") return (await (await call(rows, key, "POST", { row: value })).json()).row;
  if (op === "update") {
    const { id: row, row: change } = (value || {}) as { id?: unknown; row?: unknown };
    return (await (await call(`${rows}/${encodeURIComponent(String(row))}`, key, "PATCH", { row: change })).json()).row;
  }
  if (op === "remove") { await call(`${rows}/${encodeURIComponent(String(value))}`, key, "DELETE"); return true; }
  if (op === "read") return (await (await call(`${at(id)}/live/${encodeURIComponent(name)}`, key)).json()).value;
  if (op === "photo") return (await (await call(`${at(id)}/photo/${encodeURIComponent(name)}`, key, "POST", await smallJpeg(value))).json()).photo;
  if (op === "ask") throw new Error("visitors ask the AI only through the shared link; here use narna.tell");
  throw new Error("unknown call");
}

async function smallJpeg(file: unknown): Promise<Blob> {
  if (!(file instanceof Blob) || file.size > 30_000_000) throw new Error("choose a picture");
  const image = await createImageBitmap(file, { imageOrientation: "from-image" }).catch(() => { throw new Error("this picture cannot be read"); });
  const scale = Math.min(1, 1280 / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(image.width * scale));
  canvas.height = Math.max(1, Math.round(image.height * scale));
  const paint = canvas.getContext("2d");
  if (!paint) throw new Error("this picture cannot be read");
  paint.fillStyle = "#fff";
  paint.fillRect(0, 0, canvas.width, canvas.height);
  paint.drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((done, failed) => canvas.toBlob((blob) => (blob ? done(blob) : failed(new Error("this picture cannot be read"))), "image/jpeg", 0.8));
}

/** The NARNA screens that a page may open. */
export function screenPath(path: unknown): string | null {
  const text = String(path);
  return /^\/(?:runs|workflows|money|social-business|documents|spaces|boards|projects|desk|connections)(?:[/?][\w\-/?=&.%]*)?$/.test(text) ? text : null;
}

const FILES: Record<string, string> = {
  mp4: "video/mp4", webm: "video/webm", gif: "image/gif", png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", webp: "image/webp", csv: "text/csv", txt: "text/plain",
  json: "application/json", pdf: "application/pdf", mp3: "audio/mpeg", wav: "audio/wav", ics: "text/calendar",
};

/** A file that a page made, with a safe name. Kinds that can run are refused. */
export function pageFile(value: unknown, name: string): File {
  const safe = name.replace(/[^\p{L}\p{N}\p{M} ._()-]/gu, "_").replace(/^[. ]+/, "").slice(-100);
  const type = FILES[(safe.split(".").pop() || "").toLowerCase()];
  if (!(value instanceof Blob) || safe.indexOf(".") < 1 || !type) throw new Error("this kind of file cannot be saved");
  if (value.size > 157_286_400) throw new Error("the file is too large");
  return new File([value], safe, { type });
}

/** An address outside NARNA that a page wants to open, or null. */
export function outsideUrl(value: unknown): string | null {
  try {
    const url = new URL(String(value).slice(0, 2000));
    return ["https:", "http:", "tel:", "mailto:", "sms:"].includes(url.protocol) && url.hostname !== "invalid.invalid" ? url.href : null;
  } catch {
    return null;
  }
}

/** The answer without the code of the page: the card under it opens the page itself. */
export function withoutPageCode(text: string): string {
  return text.replace(/```html\s*<!doctype html[\s\S]*?(?:```|$)/gi, "").replace(/\n{3,}/g, "\n\n").trim();
}

/** While an answer is written: true once it is writing a page for inside NARNA. */
export const writingPage = (text: string) => /```html\s*<!doctype html/i.test(text) && /narna-space/i.test(text);

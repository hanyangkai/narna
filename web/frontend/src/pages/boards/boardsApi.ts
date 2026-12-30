import { API_BASE, getKey } from "../shop/shopApi";
import { wordsFor } from "./text";
import type { Board, BoardRow, Doc, Kind, SharedRow, ShopRow, Source, Theme } from "./model";

export class BoardError extends Error {
  constructor(readonly code: string, readonly status: number) { super(code); }
}

async function call(path: string, init: { method?: string; json?: unknown; raw?: Blob; keepalive?: boolean } = {}): Promise<Response> {
  let answer: Response;
  try {
    answer = await fetch(`${API_BASE}/v1/boards${path}`, {
      method: init.method || (init.json !== undefined || init.raw ? "POST" : "GET"), keepalive: init.keepalive,
      headers: { Authorization: `Bearer ${getKey()}`, ...(init.json !== undefined ? { "Content-Type": "application/json" } : init.raw ? { "Content-Type": init.raw.type || "application/octet-stream" } : {}) },
      body: init.json !== undefined ? JSON.stringify(init.json) : init.raw,
    });
  } catch {
    throw new BoardError("offline", 0);
  }
  if (answer.ok) return answer;
  const detail = await answer.json().then((body) => body?.detail, () => null);
  throw new BoardError(typeof detail?.code === "string" ? detail.code : answer.status === 402 || answer.status === 429 ? "plan" : answer.status === 401 ? "login" : answer.status === 413 ? "too_large" : "other", answer.status);
}
const json = async <T>(path: string, init?: Parameters<typeof call>[1]): Promise<T> => (await call(path, init)).json() as Promise<T>;
const at = (id: string) => `/${encodeURIComponent(id)}`;

/** A plain sentence for the person. The cause itself is never shown. */
export function say(error: unknown, lang: string): string {
  const words = wordsFor(lang) as unknown as Record<string, string>;
  return (error instanceof BoardError && words[`e_${error.code}`]) || words.e_other;
}

export const listBoards = () => json<{ boards: BoardRow[]; shared: SharedRow[]; shops: ShopRow[] }>("");
export const makeBoard = async (body: object) => (await json<{ board: Board }>("", { json: body })).board;
export const askBoard = async (body: object) => (await json<{ board: Board }>("/ask", { json: body })).board;
export const readBoard = (id: string) => json<{ board: Board; themes: Record<string, Theme>; shops: ShopRow[] }>(at(id));
/** The board again if someone else saved it after this version, or null. */
export const newerBoard = async (id: string, since: number) => (await json<{ board?: Board }>(`${at(id)}?since=${since}`)).board || null;
export const saveBoard = async (id: string, body: { baseVersion: number; doc?: Doc; title?: string }, keepalive = false) => (await json<{ board: BoardRow }>(at(id), { method: "PUT", json: body, keepalive })).board;
export const removeBoard = (id: string) => call(at(id), { method: "DELETE" });
export const copyBoard = async (id: string, lang: string) => (await json<{ board: BoardRow }>(`${at(id)}/copy`, { json: { lang } })).board;
export const askChange = (id: string, body: object) => json<{ say: string; board: Board }>(`${at(id)}/ask`, { json: body });
export type Version = { id: number; reason: "edit" | "ask" | "restore"; at: string };
export const listVersions = async (id: string) => (await json<{ versions: Version[] }>(`${at(id)}/versions`)).versions;
export const goBack = async (id: string, version: number, baseVersion: number) => (await json<{ board: Board }>(`${at(id)}/versions/${version}`, { json: { baseVersion } })).board;
export const liveRows = async (sources: Source[], board: string) => (await json<{ sources: Source[] }>("/rows", { json: { sources, board } })).sources;
export const readWorkbook = async (file: Blob) => (await json<{ sources: Source[] }>("/workbook", { raw: file })).sources;
export const powerpoint = async (id: string, doc?: Doc) => (await call(`${at(id)}/pptx`, { json: doc ? { doc } : {} })).blob();
export type { Kind };

// --- Pictures -------------------------------------------------------------------------------------

/** Pictures belong to the owner of the open board, also when a guest adds them. */
let openBoard = "";
export const picturesOf = (id: string) => { openBoard = id; };
const forBoard = () => (openBoard ? `?board=${encodeURIComponent(openBoard)}` : "");
const urls = new Map<string, Promise<string>>();
const ready = new Map<string, string>();

/** The picture as an address in this page. It needs the account's key, so a plain link would not load. */
export function pictureUrl(id: string): Promise<string> {
  let found = urls.get(id);
  if (!found) {
    found = call(`/images/${encodeURIComponent(id)}${forBoard()}`).then((answer) => answer.blob()).then((blob) => {
      const url = URL.createObjectURL(blob);
      ready.set(id, url);
      return url;
    });
    found.catch(() => urls.delete(id));
    urls.set(id, found);
  }
  return found;
}
export const pictureNow = (id: string) => ready.get(id);

/** canvas.toBlob waits until the browser is idle, which can take seconds. This answers at once. */
export function canvasBlob(canvas: HTMLCanvasElement, type: string, quality?: number): Blob | null {
  const [head, data] = canvas.toDataURL(type, quality).split(",");
  if (!data) return null;
  const text = atob(data);
  const bytes = new Uint8Array(text.length);
  for (let n = 0; n < text.length; n += 1) bytes[n] = text.charCodeAt(n);
  return new Blob([bytes], { type: head.slice(5).split(";")[0] });
}

/** Makes a picture small enough to send, and any kind the browser can read into JPEG or PNG. */
export async function addPicture(file: Blob): Promise<{ id: string; w: number; h: number }> {
  const url = URL.createObjectURL(file);
  try {
    const image = new Image();
    image.src = url;
    await image.decode().catch(() => { throw new BoardError("not_an_image", 0); });
    const [wide, tall] = [image.naturalWidth || 800, image.naturalHeight || 600];
    let side = Math.min(2400, Math.max(wide, tall));
    let blob: Blob | null = null;
    const clear = file.type !== "image/jpeg";
    for (let round = 0; round < 7; round += 1) {
      const scale = side / Math.max(wide, tall);
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(wide * scale));
      canvas.height = Math.max(1, Math.round(tall * scale));
      const pen = canvas.getContext("2d")!;
      pen.drawImage(image, 0, 0, canvas.width, canvas.height);
      let seeThrough = false;
      if (clear) {
        const small = document.createElement("canvas");
        small.width = small.height = 40;
        const look = small.getContext("2d")!;
        look.drawImage(image, 0, 0, 40, 40);
        const dots = look.getImageData(0, 0, 40, 40).data;
        for (let n = 3; n < dots.length; n += 4) if (dots[n] < 250) { seeThrough = true; break; }
      }
      const png = seeThrough || (clear && round === 0);
      blob = canvasBlob(canvas, png ? "image/png" : "image/jpeg", 0.86);
      if (blob && blob.size < 900_000) break;
      if (!(png && !seeThrough)) side *= 0.75;
    }
    if (!blob) throw new BoardError("not_an_image", 0);
    const { id } = await json<{ id: string }>(`/images${forBoard()}`, { raw: blob });
    const own = URL.createObjectURL(blob);
    ready.set(id, own);
    urls.set(id, Promise.resolve(own));
    return { id, w: wide, h: tall };
  } finally {
    URL.revokeObjectURL(url);
  }
}

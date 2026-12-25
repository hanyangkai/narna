import { api, ShopApiError } from "./shopApi";

export type VideoFile = { id: number; kind: "upload" | "output"; name: string; size: number; duration: number; width: number; height: number; has_audio: boolean; url: string };
export type VideoEdit = {
  id: number;
  parent_id: number | null;
  request: string;
  skill: string;
  asset_ids: number[];
  status: "queued" | "running" | "done" | "failed";
  step: "" | "listen" | "plan" | "cut" | "export";
  error: string;
  warnings: string[];
  reply: string;
  output: VideoFile | null;
};
export type VideoChannel = { channel: string; title: string; kind: string; account_id: string; name: string };
export type VideoState = {
  uploads: VideoFile[];
  edits: VideoEdit[];
  usage: { edits_used: number; edits_limit: number; bytes_used: number; bytes_limit: number; max_file_bytes: number };
  skills: { key: string; name: string; name_en: string }[];
  channels: VideoChannel[];
  keep_days: { upload: number; output: number };
};

const VIDEO = /\.(mp4|mov|m4v|webm|mkv|avi|3gp)$/i;
export const isVideoFile = (file: { name: string; type: string }): boolean => file.type.startsWith("video/") || VIDEO.test(file.name);

/** Videos attached in the main chat, waiting for the video page to pick them up. */
let handoff: { files: File[]; request: string } | null = null;
export function handVideosToEditor(files: File[], request: string): void {
  handoff = { files, request };
}
export function takeHandedVideos(): { files: File[]; request: string } | null {
  const out = handoff;
  handoff = null;
  return out;
}

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));
const MIN_CHUNK = 256 * 1024;

/** Sends a file in pieces: smaller when a proxy refuses the size, later when rate limited, resumed after a drop. */
export async function uploadVideo(
  shopId: number,
  file: Blob & { name: string },
  onProgress: (fraction: number) => void,
  call: typeof api = api,
  pause: (ms: number) => Promise<unknown> = wait,
): Promise<VideoFile> {
  const base = `/shops/${shopId}/videos/uploads`;
  const { id, max_chunk } = await call<{ id: number; max_chunk: number }>(base, { method: "POST", json: { name: file.name, size: file.size } });
  let chunk = Math.min(4 * 1024 * 1024, max_chunk);
  let offset = 0;
  let failures = 0;
  while (offset < file.size) {
    try {
      const body = file.slice(offset, offset + chunk);
      const out = await call<{ received: number }>(`${base}/${id}?offset=${offset}`, { method: "PUT", body, headers: { "Content-Type": "application/octet-stream" } });
      offset = out.received;
      failures = 0;
      onProgress(offset / file.size);
    } catch (e) {
      const status = e instanceof ShopApiError ? e.status : 0;
      if (status === 413 && chunk > MIN_CHUNK) {
        chunk = Math.max(MIN_CHUNK, Math.floor(chunk / 2));
        continue;
      }
      failures += 1;
      // A proxy's own 413 page carries no CORS header, so the browser reports it as a network error.
      if (status === 0) chunk = Math.max(MIN_CHUNK, Math.floor(chunk / 2));
      const retry = status === 0 || status === 429 || status === 502 || status === 503 || status === 504;
      if (!retry || failures > 6) throw e;
      await pause(status === 429 ? 10_000 : 1000 * failures);
    }
  }
  return (await call<{ video: VideoFile }>(`${base}/${id}/finish`, { method: "POST" })).video;
}

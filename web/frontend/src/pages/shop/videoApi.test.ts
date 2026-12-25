import { describe, expect, it } from "vitest";
import { ShopApiError } from "./shopApi";
import { handVideosToEditor, isVideoFile, takeHandedVideos, uploadVideo } from "./videoApi";

const MB = 1024 * 1024;
const fakeFile = (size: number) => Object.assign(new Blob([new Uint8Array(size)]), { name: "a.mp4" });

describe("video upload", () => {
  it("halves the piece on 413 and resumes after a dropped connection", async () => {
    const sizes: number[] = [];
    let received = 0;
    let dropped = false;
    const call = (async (path: string, init: { method?: string; body?: Blob } = {}) => {
      if (init.method === "PUT") {
        const size = init.body!.size;
        if (size > MB) throw new ShopApiError(413, "too large");
        if (!dropped && received > 0) {
          dropped = true;
          throw new TypeError("network");
        }
        expect(path.endsWith(`offset=${received}`)).toBe(true);
        sizes.push(size);
        received += size;
        return { received };
      }
      return path.endsWith("/finish") ? { video: { id: 7 } } : { id: 7, max_chunk: 8 * MB };
    }) as never;
    const video = await uploadVideo(1, fakeFile(2.5 * MB), () => undefined, call, async () => undefined);
    expect(video.id).toBe(7);
    expect(sizes).toEqual([MB, MB / 2, MB / 2, MB / 2]);
  });

  it("stops on a real refusal", async () => {
    const call = (async (_: string, init: { method?: string } = {}) => {
      if (init.method === "PUT") throw new ShopApiError(507, "disk");
      return { id: 1, max_chunk: MB };
    }) as never;
    await expect(uploadVideo(1, fakeFile(10), () => undefined, call, async () => undefined)).rejects.toThrow("disk");
  });

  it("recognises videos and hands them over once", () => {
    expect(isVideoFile({ name: "IMG_1.MOV", type: "" })).toBe(true);
    expect(isVideoFile({ name: "gia.csv", type: "text/csv" })).toBe(false);
    handVideosToEditor([], "cắt giúp");
    expect(takeHandedVideos()?.request).toBe("cắt giúp");
    expect(takeHandedVideos()).toBeNull();
  });
});

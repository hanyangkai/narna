import { afterEach, describe, expect, it, vi } from "vitest";
import { fileProblem, readChatFile } from "./chatFiles";

vi.stubGlobal("document", { documentElement: { lang: "vi" } });
const file = (name: string) => new File(["a,b"], name);
const answer = (status: number, body: unknown) => vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify(body), { status })));

afterEach(() => vi.stubGlobal("fetch", undefined));

describe("files in chat", () => {
  it("says in plain words what is wrong, and never the server's own words", async () => {
    answer(400, { detail: "old or locked file" });
    await expect(readChatFile(file("luong.xls"), "k")).rejects.toThrow(/luong\.xls: tệp có mật khẩu/);
    answer(500, { detail: "Traceback: gemini" });
    await expect(readChatFile(file("a.pdf"), "k")).rejects.toThrow(/không mở được/);
    expect(fileProblem("Ask NARNA quota exceeded: plan=free")).toMatch(/hết lượt/);
  });

  it("sees a failure that comes after a slow start", async () => {
    answer(200, { ok: false, status: 502, error: "the model is busy" });
    await expect(readChatFile(file("a.png"), "k")).rejects.toThrow(/quá tải/);
  });

  it("asks a guest to sign in for anything but text", async () => {
    await expect(readChatFile(file("a.pdf"), "")).rejects.toThrow(/đăng nhập/);
    expect(await readChatFile(file("a.csv"), "")).toEqual({ name: "a.csv", text: "a,b" });
  });
});

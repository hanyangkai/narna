import { describe, expect, it } from "vitest";
import { serverIsRestarting } from "../api";
import { stepKey } from "./steps";

const reply = (status: number, type: string) => ({ status, headers: { get: () => type } });

describe("asking while the server restarts", () => {
  it("tries again only when the proxy answered, not NARNA itself", () => {
    expect(serverIsRestarting(reply(502, "text/html"))).toBe(true);
    expect(serverIsRestarting(reply(502, "application/json"))).toBe(false);
    expect(serverIsRestarting(reply(500, "text/html"))).toBe(false);
  });
  it("names the step that makes a file", () => expect(stepKey("file_create")).toBe("step.file"));
});

import { describe, expect, it } from "vitest";
import { retryDelay, sessionEnded } from "./shopSession";

describe("shop session", () => {
  it("asks for sign-in only when the server rejects the key", () => {
    expect(sessionEnded(401)).toBe(true);
    for (const status of [null, 403, 429, 500, 502, 503]) expect(sessionEnded(status)).toBe(false);
  });

  it("slows down retries", () => {
    expect([0, 1, 2, 3, 4, 20].map(retryDelay)).toEqual([3000, 6000, 12000, 24000, 30000, 30000]);
  });
});

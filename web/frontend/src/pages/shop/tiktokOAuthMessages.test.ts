import { describe, expect, it } from "vitest";
import { normalizeTikTokOAuthReason, tiktokOAuthErrorMessage } from "./tiktokOAuthMessages";

describe("tiktokOAuthErrorMessage", () => {
  it("maps known reasons to Vietnamese copy", () => {
    expect(tiktokOAuthErrorMessage("shops_fetch_failed", "vi")).toContain("authorized_shops");
    expect(tiktokOAuthErrorMessage("token_exchange_failed", "vi")).toContain("token");
    expect(tiktokOAuthErrorMessage("no_vn_shop", "vi")).toContain("Việt Nam");
    expect(tiktokOAuthErrorMessage("tiktok_unreachable", "vi")).toContain("TikTok Shop");
  });

  it("falls back safely for unknown reasons", () => {
    expect(normalizeTikTokOAuthReason("wat")).toBe("tiktok_error");
    expect(tiktokOAuthErrorMessage(null, "vi")).toContain("Kết nối");
    expect(tiktokOAuthErrorMessage("tiktok_error", "en")).toContain("Connect");
  });
});

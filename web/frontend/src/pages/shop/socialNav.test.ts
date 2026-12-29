import { describe, expect, it } from "vitest";
import { canonicalSocialTab, SOCIAL_GROUPS, socialGroupFor } from "./socialNav";

describe("embedded social navigation", () => {
  it("exposes the social groups", () => {
    expect(SOCIAL_GROUPS.map((group) => group.id)).toEqual(["start", "overview", "teach", "inbox", "care", "content", "affiliate", "commerce", "channels"]);
    expect(canonicalSocialTab("start")).toBe("start");
  });

  it("keeps shop knowledge and the bot try screen available", () => {
    expect(canonicalSocialTab("knowledge")).toBe("knowledge");
    expect(canonicalSocialTab("playground")).toBe("playground");
    expect(socialGroupFor("knowledge").id).toBe("teach");
    expect(socialGroupFor("playground").id).toBe("teach");
    expect(SOCIAL_GROUPS.find((group) => group.id === "teach")?.views.map((view) => view.tab)).toEqual(["knowledge", "playground"]);
  });

  it("maps legacy and duplicate tabs onto the newer canonical views", () => {
    expect(canonicalSocialTab("inbox")).toBe("sc-inbox");
    expect(canonicalSocialTab("social")).toBe("sc-studio");
    expect(canonicalSocialTab("orders")).toBe("sc-orders");
    expect(canonicalSocialTab("stores")).toBe("sc-stores");
    expect(canonicalSocialTab("affiliate")).toBe("af-today");
    expect(socialGroupFor("af-money").id).toBe("affiliate");
    expect(canonicalSocialTab("billing")).toBe("billing");
    expect(socialGroupFor("billing").id).toBe("overview");
    expect(canonicalSocialTab("company")).toBe("overview");
    expect(canonicalSocialTab("chat")).toBe("overview");
    expect(socialGroupFor("sc-inbox").id).toBe("inbox");
    expect(socialGroupFor("ads").id).toBe("content");
    expect(socialGroupFor("shipping").id).toBe("commerce");
    expect(socialGroupFor("sc-analytics").id).toBe("channels");
  });
});

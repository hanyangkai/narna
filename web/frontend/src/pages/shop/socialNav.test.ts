import { describe, expect, it } from "vitest";
import { canonicalSocialTab, SOCIAL_GROUPS, socialGroupFor } from "./socialNav";

describe("embedded social navigation", () => {
  it("exposes five groups", () => {
    expect(SOCIAL_GROUPS.map((group) => group.id)).toEqual(["overview", "inbox", "content", "commerce", "channels"]);
  });

  it("maps legacy and duplicate tabs onto the newer canonical views", () => {
    expect(canonicalSocialTab("inbox")).toBe("sc-inbox");
    expect(canonicalSocialTab("social")).toBe("sc-studio");
    expect(canonicalSocialTab("orders")).toBe("sc-orders");
    expect(canonicalSocialTab("stores")).toBe("sc-stores");
    expect(canonicalSocialTab("company")).toBe("overview");
    expect(canonicalSocialTab("chat")).toBe("overview");
    expect(socialGroupFor("sc-inbox").id).toBe("inbox");
    expect(socialGroupFor("ads").id).toBe("content");
    expect(socialGroupFor("shipping").id).toBe("commerce");
    expect(socialGroupFor("sc-analytics").id).toBe("channels");
  });
});

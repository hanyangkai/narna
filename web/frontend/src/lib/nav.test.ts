import { describe, expect, it } from "vitest";
import { NAV, navItemFor, navTabFor } from "./nav";

describe("menu", () => {
  it("has five items and keeps every former page", () => {
    expect(NAV.map((item) => item.id)).toEqual(["chat", "work", "team", "sales", "settings"]);
    const reachable = NAV.flatMap((item) => [item.path, ...item.tabs.flatMap((tab) => [tab.path, ...(tab.pages || []).map((page) => page.path)])]);
    expect(Math.max(...NAV.map((item) => item.tabs.length))).toBeLessThanOrEqual(6);
    for (const old of ["/", "/workflows", "/runs", "/desk", "/companies", "/agents", "/projects", "/documents", "/boards", "/spaces", "/social-business", "/money", "/connections", "/network", "/learn", "/settings", "/billing"]) {
      expect(reachable).toContain(old);
    }
  });

  it("finds the owner of deep and old addresses", () => {
    expect(navItemFor("/companies/co_1/ceo").id).toBe("team");
    expect(navItemFor("/projects/p1").id).toBe("work");
    expect(navItemFor("/spaces/abc").id).toBe("work");
    expect(navItemFor("/app/integrations").id).toBe("settings");
    expect(navItemFor("/chat/abc").id).toBe("chat");
    expect(navItemFor("/social-business").id).toBe("sales");
  });

  it("hides the tabs inside a page that has its own", () => {
    expect(navTabFor("/companies/co_1")).toBeNull();
    expect(navTabFor("/spaces/abc")).toBeNull();
    expect(navTabFor("/boards/abc")).toBeNull();
    expect(navTabFor("/boards")).toBe("/documents");
    expect(navTabFor("/desk")).toBe("/projects");
    expect(navItemFor("/desk").id).toBe("work");
    expect(navTabFor("/agents")).toBe("/agents");
    expect(navTabFor("/connections/gmail")).toBe("/connections");
    expect(navTabFor("/billing")).toBe("/settings");
    expect(navItemFor("/billing").id).toBe("settings");
    expect(navTabFor("/")).toBeNull();
  });
});

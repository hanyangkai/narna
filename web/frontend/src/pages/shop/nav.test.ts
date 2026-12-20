import { describe, expect, it } from "vitest";
import {
  contentSection,
  DEFAULT_PAGE,
  isKnownTab,
  MODULES,
  moduleFor,
  pageMeta,
  resolvePage,
  TAB_ALIASES,
} from "./nav";

describe("shop application navigation", () => {
  it("lands on the overview dashboard when no tab is given", () => {
    expect(resolvePage(null)).toBe("overview");
    expect(resolvePage("")).toBe("overview");
    expect(DEFAULT_PAGE).toBe("overview");
  });

  it("keeps every legacy shop tab working", () => {
    const legacy = [
      "assistant",
      "skills",
      "overview",
      "business",
      "customers",
      "channels",
      "content",
      "orders",
      "shipping",
      "ads",
      "knowledge",
      "addons",
      "billing",
    ];
    for (const tab of legacy) {
      expect(resolvePage(tab)).toBe(tab);
      expect(isKnownTab(tab)).toBe(true);
    }
  });

  it("maps module aliases onto the existing pages", () => {
    expect(resolvePage("analytics")).toBe("business");
    expect(resolvePage("workforce")).toBe("agents");
    expect(resolvePage("integrations")).toBe("health");
    expect(resolvePage("settings")).toBe("workspace");
    expect(resolvePage("billing")).toBe("billing");
    expect(resolvePage("commerce")).toBe("orders");
    expect(Object.keys(TAB_ALIASES).length).toBeGreaterThan(0);
  });

  it("falls back to overview for unknown tabs", () => {
    expect(resolvePage("not-a-page")).toBe("overview");
    expect(isKnownTab("not-a-page")).toBe(false);
  });

  it("covers the ten application modules", () => {
    expect(MODULES.map((m) => m.id)).toEqual([
      "overview",
      "business",
      "social",
      "commerce",
      "workforce",
      "automations",
      "analytics",
      "knowledge",
      "integrations",
      "settings",
    ]);
  });

  it("places analytics on the existing business dashboard tab", () => {
    expect(moduleFor("business")).toBe("analytics");
    expect(pageMeta("business").page.label).toBe("Hiệu suất");
    expect(moduleFor("tasks")).toBe("business");
    expect(moduleFor("calendar")).toBe("social");
    expect(moduleFor("runs")).toBe("workforce");
    expect(moduleFor("health")).toBe("integrations");
    expect(moduleFor("members")).toBe("settings");
    expect(moduleFor("projects")).toBe("business");
    expect(moduleFor("inventory")).toBe("commerce");
    expect(moduleFor("finance")).toBe("analytics");
    expect(moduleFor("memory")).toBe("knowledge");
    expect(moduleFor("security")).toBe("settings");
  });

  it("splits the old content tab into dedicated social pages", () => {
    expect(contentSection("social")).toBe("posts");
    expect(contentSection("inbox")).toBe("inbox");
    expect(contentSection("comments")).toBe("comments");
    expect(contentSection("content")).toBe("all");
    expect(contentSection("orders")).toBeNull();
  });
});

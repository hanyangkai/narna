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
  it("lands on the chat workspace when no tab is given", () => {
    expect(resolvePage(null)).toBe("chat");
    expect(resolvePage("")).toBe("chat");
    expect(DEFAULT_PAGE).toBe("chat");
    expect(resolvePage("home")).toBe("home");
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

  it("falls back to the chat workspace for unknown tabs", () => {
    expect(resolvePage("not-a-page")).toBe("chat");
    expect(isKnownTab("not-a-page")).toBe(false);
  });

  it("puts the AI workspace first and keeps business modules", () => {
    expect(MODULES.map((m) => m.id)).toEqual([
      "home",
      "company",
      "helpers",
      "social",
      "business",
      "commerce",
      "analytics",
      "knowledge",
      "integrations",
      "settings",
    ]);
    expect(MODULES[0].section).toBe("primary");
    expect(MODULES.find((m) => m.id === "company")?.section).toBe("primary");
    expect(MODULES.find((m) => m.id === "helpers")?.section).toBe("primary");
    expect(MODULES.find((m) => m.id === "social")?.section).toBe("primary");
    expect(MODULES.find((m) => m.id === "business")?.section).toBe("operations");
    expect(MODULES[0].pages.map((page) => page.id)).toEqual([
      "chat",
      "home",
      "agents",
      "templates",
      "skills",
      "tasks",
      "command",
      "automations",
      "runs",
      "sc-agents",
      "sc-command",
    ]);
    expect(resolvePage("sc-orders")).toBe("sc-orders");
    expect(moduleFor("sc-orders")).toBe("commerce");
    expect(moduleFor("sc-inbox")).toBe("social");
    expect(isKnownTab("sc-analytics")).toBe(true);
  });

  it("keeps analytics on the existing business dashboard tab", () => {
    expect(moduleFor("business")).toBe("analytics");
    expect(pageMeta("business").page.label).toBe("Hiệu suất");
    expect(moduleFor("chat")).toBe("home");
    expect(moduleFor("tasks")).toBe("home");
    expect(moduleFor("overview")).toBe("business");
    expect(moduleFor("calendar")).toBe("social");
    expect(moduleFor("company_ceo")).toBe("company");
    expect(moduleFor("helpers")).toBe("helpers");
    expect(resolvePage("company")).toBe("company");
    expect(moduleFor("runs")).toBe("home");
    expect(moduleFor("skills")).toBe("home");
    expect(moduleFor("command")).toBe("home");
    expect(resolvePage("command")).toBe("command");
    expect(moduleFor("health")).toBe("integrations");
    expect(moduleFor("members")).toBe("settings");
    expect(moduleFor("projects")).toBe("business");
    expect(moduleFor("inventory")).toBe("commerce");
    expect(moduleFor("finance")).toBe("analytics");
    expect(moduleFor("memory")).toBe("analytics");
    expect(moduleFor("security")).toBe("settings");
    expect(pageMeta("agent").page.label).toBe("Chi tiết agent");
  });

  it("splits the old content tab into dedicated social pages", () => {
    expect(contentSection("social")).toBe("posts");
    expect(contentSection("inbox")).toBe("inbox");
    expect(contentSection("comments")).toBe("comments");
    expect(contentSection("content")).toBe("all");
    expect(contentSection("orders")).toBeNull();
  });
});

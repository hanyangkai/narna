import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { vi } from "../i18n/vi";
import { agentName, agentSummary } from "./agentText";
import { actionSummary, connectorDescription, pastesToken, tokenHelp } from "./connectorText";

describe("server text in the person's language", () => {
  it("translates known text and keeps the rest", () => {
    const gmail = { id: "gmail", description: "Read mail", authType: "oauth2", implemented: true };
    expect(connectorDescription(gmail, "en")).toBe("Read mail");
    expect(connectorDescription(gmail, "vi")).toContain("phải được duyệt");
    expect(connectorDescription({ ...gmail, id: "new_app" }, "vi")).toBe("Read mail");
    expect(connectorDescription({ ...gmail, id: "google_ads", implemented: false }, "vi")).toContain("chưa dùng được");
    expect(actionSummary("Search messages", "vi")).toBe("Tìm thư");
    expect(actionSummary("Something new", "vi")).toBe("Something new");
    expect(agentName("Customer Support", "vi")).toBe("Chăm sóc khách hàng");
    expect(agentName("Bé Na", "vi")).toBe("Bé Na");
    expect(agentSummary("Bé Na", "Sells shirts", "vi")).toBe("Sells shirts");
  });

  it("asks for a token only while the sign-in page is closed", () => {
    expect(pastesToken({ authType: "api_key" })).toBe(true);
    expect(pastesToken({ authType: "oauth2", ownToken: true, signIn: false })).toBe(true);
    expect(pastesToken({ authType: "oauth2", ownToken: true, signIn: true })).toBe(false);
    expect(pastesToken({ authType: "oauth2", signIn: false })).toBe(false);
    expect(tokenHelp("notion", "vi")?.text).toContain("Connections");
    expect(tokenHelp("gmail", "vi")).toBeNull();
  });

  it("has the same keys and placeholders in both languages", () => {
    expect(Object.keys(vi).sort()).toEqual(Object.keys(en).sort());
    const marks = (text: string) => (text.match(/\{\w+\}/g) || []).sort();
    for (const key of Object.keys(en) as Array<keyof typeof en>) expect([key, marks(vi[key])]).toEqual([key, marks(en[key])]);
  });
});

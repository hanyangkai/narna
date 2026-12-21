import { describe, expect, it } from "vitest";
import { detectLang } from "./detect";
import { en } from "./en";
import { vi } from "./vi";

describe("language detection", () => {
  it("prefers a saved preference", () => {
    expect(detectLang("vi", "en-US")).toBe("vi");
    expect(detectLang("en", "vi-VN")).toBe("en");
  });

  it("falls back to the browser language, then English", () => {
    expect(detectLang(null, "vi-VN")).toBe("vi");
    expect(detectLang(null, "en-GB")).toBe("en");
    expect(detectLang(null, undefined)).toBe("en");
    expect(detectLang("fr", "de-DE")).toBe("en");
  });

  it("keeps English and Vietnamese dictionaries aligned", () => {
    expect(Object.keys(vi).sort()).toEqual(Object.keys(en).sort());
  });
});

import { readdirSync, readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

// Rules the owner of NARNA set after seeing them broken in front of shop owners. See AGENTS.md.
const SRC = path.resolve(__dirname);
const files = (readdirSync(SRC, { recursive: true }) as string[])
  .map((name) => name.split(path.sep).join("/"))
  .filter((name) => /\.tsx?$/.test(name) && !name.includes(".test."));

function lines(pattern: RegExp, among: string[]): string[] {
  return among.flatMap((name) =>
    readFileSync(path.join(SRC, name), "utf8").split("\n")
      .flatMap((line, i) => (pattern.test(line.replace(/\/\/.*$/, "")) ? [`${name}:${i + 1} ${line.trim().slice(0, 120)}`] : [])));
}

describe("what shop owners see", () => {
  const shop = files.filter((name) => name.startsWith("pages/shop/"));

  it("never names a server setting", () => {
    expect(lines(/\b(?:NANA|UAP|NARNA)_[A-Z_]{3,}/, shop)).toEqual([]);
  });

  it("never names the AI model or its provider", () => {
    expect(lines(/\b(?:gemini|openrouter|openai|gpt-\d|llama|LLM)\b/i, shop)).toEqual([]);
  });
});

it("signs people in at one place", () => {
  const callers = new Set(lines(/\/v1\/auth\/login|\/member-login/, files).map((hit) => hit.split(":")[0]));
  expect([...callers].sort()).toEqual(["api.ts", "pages/app/AppWorkspace.tsx"]);
});

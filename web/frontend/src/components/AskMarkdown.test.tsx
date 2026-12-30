import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AskMarkdown } from "./AskMarkdown";
import { stepKey, summarizeSteps } from "../lib/steps";

const html = (source: string) => renderToStaticMarkup(<AskMarkdown source={source} />);

describe("AskMarkdown", () => {
  it("keeps numbered lists as lists", () => {
    const out = html("Việc cần làm:\n1. Chụp ảnh\n2. Viết bài\n\n3. Đăng bài");
    expect(out).toContain("<p>Việc cần làm:</p>");
    expect(out).toContain('<ol start="1"><li>Chụp ảnh</li><li>Viết bài</li><li>Đăng bài</li></ol>');
  });

  it("folds the code of a whole web page and nothing else", () => {
    expect(html("Đây ạ:\n```html\n<!DOCTYPE html>\n<html></html>\n```")).toContain("<details");
    expect(html("```html\n<b>x</b>\n```")).not.toContain("<details");
  });

  it("nests bullets under a numbered item", () => {
    const out = html("1. **Tuần 1**\n   - Đăng 5 bài\n   - Trả lời khách\n2. Tuần 2");
    expect(out).toContain('<ol start="1"><li><strong>Tuần 1</strong><ul><li>Đăng 5 bài</li><li>Trả lời khách</li></ul></li><li>Tuần 2</li></ol>');
  });

  it("keeps line breaks inside a paragraph", () => {
    expect(html("Tên: Áo thun\nGiá: 120k")).toContain("<p>Tên: Áo thun<br/>Giá: 120k</p>");
  });

  it("renders deep headings, rules, quotes, and emphasis without raw marks", () => {
    const out = html("#### Kết quả\n---\n> Lưu ý\n\n*Tạm tính* 2*3");
    expect(out).toContain("<h3>Kết quả</h3><hr/><blockquote>Lưu ý</blockquote>");
    expect(out).toContain("<em>Tạm tính</em> 2*3");
  });

  it("never renders raw HTML and always finishes", () => {
    expect(html("[Duyệt](/social-business?tab=approvals)")).toContain("href=\"/social-business?tab=approvals\"");
    expect(html("[x](/logout)")).not.toContain("<a");
    expect(html("<img src=x onerror=alert(1)>\n#khongphaitieude\n> ")).toContain("&lt;img");
    expect(html("- a\n    - b\n  - c\n1) d\n```js\nx")).toContain("<code>");
  });
});

describe("steps", () => {
  it("hides tool names and internal steps", () => {
    expect(stepKey("find_tools")).toBeNull();
    expect(stepKey("mcp_abc_do")).toBe("step.app");
    expect(summarizeSteps([
      { tool: "web_search", result: { ok: false } },
      { tool: "web_fetch", result: { ok: true } },
      { tool: "gmail_search", result: { ok: false, code: "not_connected" } },
      { tool: "shell_exec", result: { ok: false, needsApproval: true } },
    ])).toEqual([
      { key: "step.web", failed: false },
      { key: "step.email", failed: true, connectPath: "/connections" },
    ]);
  });
});

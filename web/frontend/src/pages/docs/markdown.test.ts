// @vitest-environment happy-dom
import { Editor } from "@tiptap/core";
import { afterEach, describe, expect, it } from "vitest";
import importTest from "../../../../backend/tests/test_live_docs_import.py?raw";
import { applyMarkdown, chosenRange, extensions, mergeMarkdown, parse, putMarkdown, rangeMarkdown, spaced } from "./markdown";

// An editor left open looks at the page a moment later, when the test's page is already gone.
const open: Editor[] = [];
afterEach(() => { open.splice(0).forEach((editor) => editor.destroy()); });

const make = (markdown = "") => {
  const editor = new Editor({ extensions: extensions() });
  open.push(editor);
  if (markdown) applyMarkdown(editor, markdown);
  return editor;
};
const round = (markdown: string) => make(markdown).getMarkdown();

const CONTRACT = `# HỢP ĐỒNG

**Bên A:** [......] <u>ký</u> ~~bỏ~~ [trang](https://narna.org/a_b) 5 * 3 < 20 & 2

- một
  - hai
- ba

2. hai
3. ba

> trích

- [ ] việc
- [x] xong

| Tên | Giá |
| --- | --: |
| a\\|b<br>c | **1** |

---

cuối`;

describe("saved Markdown", () => {
  it("comes back the same after it was opened once", () => {
    const once = round(CONTRACT);
    expect(round(once)).toBe(once);
    for (const part of ["# HỢP ĐỒNG", "<u>ký</u>", "~~bỏ~~", "  - hai", "2. hai", "> trích", "- [x] xong", "a\\|b<br>c", "---", "cuối"]) expect(once).toContain(part);
  });
  it.each(["1. Bên A", "# thẻ", "- gạch", "> hơn", "a * b * c", "1) x", "---", "a_b_c <b>x</b>", "| a |", "[......]"])("keeps %s as typed text", (text) => {
    const editor = make();
    editor.commands.setContent({ type: "doc", content: [{ type: "paragraph", content: [{ type: "text", text }] }, { type: "paragraph", content: [{ type: "text", text: "sau" }] }] });
    const again = make(editor.getMarkdown());
    expect(again.getJSON().content?.map((node) => [node.type, node.content?.[0].text])).toEqual([["paragraph", text], ["paragraph", "sau"]]);
  });
  it("keeps empty lines and splits lines that follow each other", () => {
    expect(parse(make(), "Bên A: x\nĐịa chỉ: y").content).toHaveLength(2);
    expect(spaced("- a\n- b\nxong\n\n```\na\nb\n```\nA  \nB")).toBe("- a\n- b\n\nxong\n\n```\na\nb\n```\nA  \nB");
    const editor = make();
    editor.commands.setContent("<p>a</p><p></p><p></p><p>b</p>");
    expect(make(editor.getMarkdown()).getJSON().content).toHaveLength(4);
  });
  it("does not make a script link", () => {
    expect(JSON.stringify(make("[x](javascript:alert(1)) <script>a</script> <img src=x onerror=a>").getHTML())).not.toMatch(/href=.{0,3}javascript|<script|<img/);
  });
});

describe("changes from elsewhere", () => {
  it("leaves the cursor in its paragraph", () => {
    const editor = make("một\n\nhai\n\nba");
    editor.commands.setTextSelection(8); // inside "hai"
    applyMarkdown(editor, "một thêm\n\nhai\n\nba\n\nbốn");
    expect(editor.state.selection.$from.parent.textContent).toBe("hai");
    expect(editor.getMarkdown()).toBe("một thêm\n\nhai\n\nba\n\nbốn");
    editor.commands.undo();
    expect(editor.getMarkdown()).toContain("bốn");
  });
  it("joins two edits", () => {
    const editor = make();
    expect(mergeMarkdown(editor, "a\n\nb\n\nc", "A\n\nb\n\nc", "a\n\nb\n\nC")).toEqual({ content: "A\n\nb\n\nC", clash: false });
    expect(mergeMarkdown(editor, "a\n\nb", "A\n\nb", "aa\n\nb")).toEqual({ content: "A\n\nb", clash: true });
  });
  it("applies nested lists and tables exactly", () => {
    const editor = make(CONTRACT);
    const next = CONTRACT.replace("  - hai\n- ba", "  - hai\n    - sâu\n- ba").replace("| a\\|b<br>c | **1** |", "| x | 1 |\n| y | 2 |");
    applyMarkdown(editor, next);
    expect(editor.getMarkdown()).toBe(round(next));
  });
});

describe("a change by NARNA", () => {
  it("takes words, or whole blocks, and puts text back in their place", () => {
    const editor = make("Xin chào các bạn\n\n- a\n- b\n\ncuối");
    editor.commands.setTextSelection({ from: 5, to: 9 });
    const words = chosenRange(editor)!;
    expect(rangeMarkdown(editor, words)).toBe("chào");
    putMarkdown(editor, words, "gửi **lời**");
    expect(editor.getMarkdown()).toBe("Xin gửi **lời** các bạn\n\n- a\n- b\n\ncuối");
    const list = editor.state.doc.child(0).nodeSize + 3;
    editor.commands.setTextSelection({ from: list, to: list + 1 });
    const block = chosenRange(editor)!;
    expect(rangeMarkdown(editor, block)).toBe("- a\n- b");
    putMarkdown(editor, block, "## Mới\n\nđoạn");
    expect(editor.getMarkdown()).toBe("Xin gửi **lời** các bạn\n\n## Mới\n\nđoạn\n\ncuối");
  });
  it("fills an empty document", () => {
    const editor = make();
    putMarkdown(editor, { from: 0, to: editor.state.doc.content.size }, "# A\n\nb");
    expect(editor.getMarkdown()).toBe("# A\n\nb");
  });
});

describe("an uploaded Word file", () => {
  // The same text as CONTRACT in web/backend/tests/test_live_docs_import.py, which reads it out of a real file.
  const file = importTest.split('CONTRACT = """')[1].split('"""')[0].replaceAll("\\\\", "\\");
  it("opens with its headings, marks, lists, and table", () => {
    const html = make(file).getHTML();
    for (const part of ["HỢP ĐỒNG DỊCH VỤ</h1>", "1. Bên A: <strong>Công ty</strong> ", " * [x] &lt;b&gt;", "<u>trả trước</u>", "Điều 1. Phạm vi</h2>", "a|b", "Trả tiền"]) expect(html).toContain(part);
    expect(html).toMatch(/<ul>.*Chụp ảnh.*<ul>.*Ảnh mẫu.*<\/ul>.*<\/ul>.*<ol>.*Ký/s);
    expect(round(round(file))).toBe(round(file));
  });
});

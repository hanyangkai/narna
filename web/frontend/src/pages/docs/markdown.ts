/** The document editor's parts, and the way between its saved Markdown and what is on the screen. */

import { type AnyExtension, Editor, type JSONContent } from "@tiptap/core";
import { TaskItem, TaskList } from "@tiptap/extension-list";
import { TableKit } from "@tiptap/extension-table";
import { Paragraph } from "@tiptap/extension-paragraph";
import { Placeholder } from "@tiptap/extensions";
import { Markdown } from "@tiptap/markdown";
import StarterKit from "@tiptap/starter-kit";
import { hunks, mergeBlocks } from "./merge";

/** "1. Bên A" typed as plain text must not come back as a list. */
const START = /^(#{1,6}(?=\s|$)|[-+](?=\s|$)|>|\||(?:-{3,}|={3,})(?=\s*$))/;
const PlainParagraph = Paragraph.extend({
  renderMarkdown(node, helpers, context) {
    const text = (this.parent?.(node, helpers, context) as string | undefined) ?? helpers.renderChildren(node.content || []);
    return text.replace(START, "\\$1").replace(/^(\d+)([.)])(?=\s|$)/, "$1\\$2");
  },
});

export function extensions(placeholder = ""): AnyExtension[] {
  return [
    StarterKit.configure({ paragraph: false, heading: { levels: [1, 2, 3, 4] }, link: { openOnClick: false, autolink: true, defaultProtocol: "https" } }),
    PlainParagraph,
    TableKit.configure({ table: { resizable: false } }),
    TaskList,
    TaskItem.configure({ nested: true }),
    Placeholder.configure({ placeholder }),
    Markdown,
  ];
}

/** Two lines of text that follow each other become two paragraphs, as the person or the model meant them. */
export function spaced(markdown: string): string {
  const lines = markdown.replace(/\r\n?/g, "\n").split("\n");
  const out: string[] = [];
  let code = false;
  const plain = (line: string | undefined) => Boolean(line?.trim()) && !/^\s|^(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|>|\||```|~~~|(?:-{3,}|\*{3,}|_{3,}|={3,})\s*$)/.test(line as string);
  lines.forEach((line, index) => {
    if (/^\s*(```|~~~)/.test(line)) code = !code;
    const before = lines[index - 1];
    const listed = /^\s*(?:[-*+]|\d+[.)])\s/.test(before || "");
    if (!code && index && plain(line) && (plain(before) || listed) && !/(?: {2}|\\)$/.test(before)) out.push("");
    out.push(line);
  });
  return out.join("\n");
}

export const parse = (editor: Editor, markdown: string): JSONContent => editor.markdown!.parse(spaced(markdown));

/** Change only the blocks that differ, so that the cursor stays where it is. */
export function applyMarkdown(editor: Editor, markdown: string) {
  const next = editor.schema.nodeFromJSON(parse(editor, markdown));
  const { doc, tr } = editor.state;
  const keys = (node: typeof doc) => Array.from({ length: node.childCount }, (_, at) => JSON.stringify(node.child(at).toJSON()));
  const starts = [0];
  doc.forEach((node) => starts.push(starts[starts.length - 1] + node.nodeSize));
  let shift = 0; // how much longer the new list of blocks is, up to this change
  const changes = hunks(keys(doc), keys(next)).map((hunk) => {
    const from = hunk.from + shift;
    shift += hunk.items.length - (hunk.to - hunk.from);
    return { from: starts[hunk.from], to: starts[hunk.to], blocks: hunk.items.map((_, at) => next.child(from + at)) };
  });
  if (!changes.length) return;
  changes.reverse().forEach((change) => tr.replaceWith(change.from, change.to, change.blocks));
  editor.view.dispatch(tr.setMeta("addToHistory", false).setMeta("remote", true));
}

export function mergeMarkdown(editor: Editor, base: string, mine: string, theirs: string): { content: string; clash: boolean } {
  const blocks = (markdown: string) => (parse(editor, markdown).content || []).map((node) => JSON.stringify(node));
  const joined = mergeBlocks(blocks(base), blocks(mine), blocks(theirs));
  return { content: editor.markdown!.serialize({ type: "doc", content: joined.items.map((item) => JSON.parse(item) as JSONContent) }), clash: joined.clash };
}

export type Range = { from: number; to: number };

/** What the person means by the selection: words inside one paragraph as they are, otherwise whole blocks. */
export function chosenRange(editor: Editor): Range | null {
  const { from, to, $from, $to, empty } = editor.state.selection;
  if (empty) return null;
  if ($from.sameParent($to) && $from.depth === 1 && (from > $from.start() || to < $from.end())) return { from, to };
  return { from: $from.depth ? $from.before(1) : from, to: $to.depth ? $to.after(1) : to };
}

export const rangeMarkdown = (editor: Editor, range: Range): string =>
  editor.markdown!.serialize({ type: "doc", content: editor.state.doc.slice(range.from, range.to).content.toJSON() as JSONContent[] });

/** Put Markdown in place of a range. One paragraph into the middle of another goes in as words. */
export function putMarkdown(editor: Editor, range: Range, markdown: string) {
  const nodes = (parse(editor, markdown).content || []).filter((node) => node.type !== "paragraph" || node.content?.length);
  const inside = editor.state.doc.resolve(range.from).parent.isTextblock;
  const empty = inside && !editor.state.doc.resolve(range.from).parent.content.size;
  const words = inside && !empty && nodes.length === 1 && nodes[0].type === "paragraph" ? nodes[0].content : null;
  editor.chain().focus().insertContentAt(range, words || nodes).run();
}

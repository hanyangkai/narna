/** Detect Claude-style artifacts from assistant markdown. */

export type AskArtifactKind = "markdown" | "code" | "html" | "svg" | "mermaid" | "table";

export type AskArtifact = {
  id: string;
  title: string;
  kind: AskArtifactKind;
  language: string;
  content: string;
};

const FENCE_RE = /```([^\n`]*)\n([\s\S]*?)```/g;

function titleFor(kind: AskArtifactKind, language: string, index: number): string {
  if (kind === "html") return "HTML preview";
  if (kind === "svg") return "SVG graphic";
  if (kind === "mermaid") return "Mermaid diagram";
  if (kind === "table") return "Table";
  if (kind === "markdown") return "Document";
  return language ? `${language} code` : `Code block ${index + 1}`;
}

function kindFromLang(lang: string, body: string): AskArtifactKind {
  const l = lang.toLowerCase();
  if (l === "html" || l === "htm") return "html";
  if (l === "svg") return "svg";
  if (l === "mermaid") return "mermaid";
  if (l === "md" || l === "markdown") return "markdown";
  if (!l && body.trimStart().startsWith("<svg")) return "svg";
  if (!l && /^\s*<(?:!doctype\s+html|html|body|div|section|main)\b/i.test(body)) return "html";
  return "code";
}

function extractTables(source: string): AskArtifact[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const out: AskArtifact[] = [];
  let i = 0;
  let n = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1])) {
      const block: string[] = [line, lines[i + 1]];
      i += 2;
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        block.push(lines[i]);
        i++;
      }
      if (block.length >= 3) {
        out.push({
          id: `table-${n}`,
          title: titleFor("table", "", n),
          kind: "table",
          language: "markdown",
          content: block.join("\n"),
        });
        n++;
      }
      continue;
    }
    i++;
  }
  return out;
}

/** Pull substantial fenced blocks + markdown tables suitable for the Artifacts pane. */
export function extractAskArtifacts(source: string): AskArtifact[] {
  const text = source || "";
  const artifacts: AskArtifact[] = [];
  let match: RegExpExecArray | null;
  FENCE_RE.lastIndex = 0;
  let index = 0;
  while ((match = FENCE_RE.exec(text))) {
    const language = (match[1] || "").trim().split(/\s+/)[0] || "";
    const content = (match[2] || "").replace(/\n$/, "");
    if (content.trim().length < 24 && language.toLowerCase() !== "mermaid" && language.toLowerCase() !== "svg") {
      index++;
      continue;
    }
    const kind = kindFromLang(language, content);
    // Skip tiny JSON tool stubs
    if (kind === "code" && language.toLowerCase() === "json" && /"tool"\s*:/.test(content) && content.length < 400) {
      index++;
      continue;
    }
    artifacts.push({
      id: `fence-${index}`,
      title: titleFor(kind, language, index),
      kind,
      language: language || (kind === "html" ? "html" : kind === "svg" ? "svg" : "text"),
      content,
    });
    index++;
  }
  for (const table of extractTables(text)) {
    if (!artifacts.some((a) => a.content === table.content)) artifacts.push(table);
  }
  // Whole-message markdown document when long and no fences
  if (!artifacts.length && text.trim().length > 600 && /^#\s+/m.test(text)) {
    artifacts.push({
      id: "doc-0",
      title: "Document",
      kind: "markdown",
      language: "markdown",
      content: text.trim(),
    });
  }
  return artifacts.slice(0, 8);
}

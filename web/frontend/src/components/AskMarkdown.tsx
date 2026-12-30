import { useState, type ReactNode } from "react";
import { useLang } from "../i18n";

function inline(text: string, keyPrefix: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  const pattern = /(`[^`]+`|\*\*[^*]+\*\*|\*[^*\s](?:[^*]*[^*\s])?\*(?!\w)|\[[^\]]+\]\((?:https?:\/\/[^)\s]+|\/social-business\?tab=[\w-]+)\))/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  while ((match = pattern.exec(text))) {
    if (match.index > last) nodes.push(text.slice(last, match.index));
    const token = match[0];
    const key = `${keyPrefix}-${i++}`;
    if (token.startsWith("`")) {
      nodes.push(<code key={key}>{token.slice(1, -1)}</code>);
    } else if (token.startsWith("**")) {
      nodes.push(<strong key={key}>{token.slice(2, -2)}</strong>);
    } else if (token.startsWith("*")) {
      nodes.push(<em key={key}>{token.slice(1, -1)}</em>);
    } else {
      const link = token.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+|\/social-business\?tab=[\w-]+)\)$/);
      if (link) {
        nodes.push(
          <a key={key} href={link[2]} target="_blank" rel="noreferrer">
            {link[1]}
          </a>
        );
      } else {
        nodes.push(token);
      }
    }
    last = match.index + token.length;
  }
  if (last < text.length) nodes.push(text.slice(last));
  return nodes;
}

const CODE_TOKEN = /(#[^\n]*|\/\/[^\n]*|\/\*[\s\S]*?\*\/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b(?:const|let|var|function|return|if|else|for|while|class|import|from|export|async|await|try|catch|def|in|True|False|None|true|false|null|elif|except|finally|with|lambda|yield|pass|break|continue|switch|case|new|this|public|private|static|void|int|str|bool)\b)/g;

function highlightCode(source: string): ReactNode[] {
  const nodes: ReactNode[] = [];
  CODE_TOKEN.lastIndex = 0;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  while ((match = CODE_TOKEN.exec(source))) {
    if (match.index > last) nodes.push(source.slice(last, match.index));
    const token = match[0];
    const kind = token.startsWith("//") || token.startsWith("/*") || token.startsWith("#")
      ? "tok-comment"
      : token.startsWith("\"") || token.startsWith("'")
        ? "tok-string"
        : /^\d/.test(token)
          ? "tok-number"
          : "tok-keyword";
    nodes.push(
      <span key={`tok-${i++}`} className={kind}>
        {token}
      </span>
    );
    last = match.index + token.length;
  }
  if (last < source.length) nodes.push(source.slice(last));
  return nodes;
}

function CodeBlock({ language, code }: { language: string; code: string }) {
  const [copied, setCopied] = useState(false);
  const { t } = useLang();
  const block = (
    <div className="ask-code-wrap">
      <div className="ask-code-bar">
        <span className="ask-code-lang">{language || "code"}</span>
        <button
          type="button"
          className="ask-code-copy"
          onClick={() => {
            void navigator.clipboard.writeText(code).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1200);
            });
          }}
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="ask-code">
        <code>{highlightCode(code)}</code>
      </pre>
    </div>
  );
  // A whole web page is opened or shared with the buttons under the answer. Its code only gets in the way.
  if (/^\s*<!doctype html/i.test(code)) return <details className="ask-code-page"><summary>{t("share.code")}</summary>{block}</details>;
  return block;
}

const LIST_ITEM = /^(\s*)([-*•]|\d{1,3}[.)])\s+(.*)$/;
const RULE = /^\s*(?:-{3,}|\*{3,}|_{3,})\s*$/;

/** Keep the line breaks the writer put inside a paragraph. */
function withBreaks(lines: string[], keyPrefix: string): ReactNode[] {
  return lines.flatMap((line, index) => {
    const nodes = inline(line.trim(), `${keyPrefix}-${index}`);
    return index ? [<br key={`${keyPrefix}-br-${index}`} />, ...nodes] : nodes;
  });
}

type ListEntry = { indent: number; ordered: boolean; start: number; lines: string[] };

/** Read a run of list lines, including wrapped lines and blank lines between items. */
function readList(lines: string[], from: number): { entries: ListEntry[]; next: number } {
  const entries: ListEntry[] = [];
  let i = from;
  while (i < lines.length) {
    const match = RULE.test(lines[i]) ? null : lines[i].match(LIST_ITEM);
    if (match) {
      const ordered = /\d/.test(match[2]);
      entries.push({ indent: match[1].replace(/\t/g, "    ").length, ordered, start: ordered ? parseInt(match[2], 10) : 1, lines: [match[3]] });
      i++;
      continue;
    }
    if (!lines[i].trim()) {
      let ahead = i + 1;
      while (ahead < lines.length && !lines[ahead].trim()) ahead++;
      if (ahead < lines.length && !RULE.test(lines[ahead]) && LIST_ITEM.test(lines[ahead])) {
        i = ahead;
        continue;
      }
      break;
    }
    if (/^\s{2,}\S/.test(lines[i]) && !lines[i].trim().startsWith("```")) {
      entries[entries.length - 1].lines.push(lines[i]);
      i++;
      continue;
    }
    break;
  }
  return { entries, next: i };
}

function renderList(entries: ListEntry[], key: string): ReactNode[] {
  const out: ReactNode[] = [];
  let i = 0;
  while (i < entries.length) {
    const { indent, ordered, start } = entries[i];
    const items: ReactNode[] = [];
    while (i < entries.length && (entries[i].indent > indent || (entries[i].ordered === ordered && entries[i].indent === indent))) {
      const entry = entries[i];
      const children: ListEntry[] = [];
      i++;
      while (i < entries.length && entries[i].indent > indent) children.push(entries[i++]);
      const itemKey = `${key}-${i}`;
      items.push(<li key={itemKey}>{withBreaks(entry.lines, itemKey)}{children.length ? renderList(children, itemKey) : null}</li>);
    }
    const listKey = `${key}-list-${out.length}`;
    out.push(ordered ? <ol key={listKey} start={start}>{items}</ol> : <ul key={listKey}>{items}</ul>);
    // A shallower entry than the first one starts a list of its own.
  }
  return out;
}

/** Safe, dependency-free markdown for Ask answers. Raw HTML is never interpreted. */
export function AskMarkdown({ source }: { source: string }) {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const blocks: ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];
    if (line.trimStart().startsWith("```")) {
      const language = line.trimStart().slice(3).trim().split(/\s+/)[0] || "";
      const code: string[] = [];
      i++;
      while (i < lines.length && !lines[i].trimStart().startsWith("```")) {
        code.push(lines[i]);
        i++;
      }
      if (i < lines.length) i++;
      blocks.push(<CodeBlock key={key++} language={language} code={code.join("\n")} />);
      continue;
    }
    const heading = line.match(/^(#{1,6})\s+(.*?)\s*#*$/);
    if (heading) {
      const Tag = (["h1", "h2", "h3"] as const)[Math.min(heading[1].length, 3) - 1];
      blocks.push(<Tag key={key++}>{inline(heading[2], `h-${key}`)}</Tag>);
      i++;
      continue;
    }
    if (RULE.test(line)) {
      blocks.push(<hr key={key++} />);
      i++;
      continue;
    }
    if (/^\s*>/.test(line)) {
      const quote: string[] = [];
      while (i < lines.length && /^\s*>/.test(lines[i])) {
        quote.push(lines[i].replace(/^\s*>\s?/, ""));
        i++;
      }
      blocks.push(<blockquote key={key++}>{withBreaks(quote, `q-${key}`)}</blockquote>);
      continue;
    }
    if (line.includes("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1])) {
      const rows: string[][] = [];
      const split = (value: string) =>
        value
          .replace(/^\s*\|/, "")
          .replace(/\|\s*$/, "")
          .split("|")
          .map((cell) => cell.trim());
      rows.push(split(line));
      i += 2;
      while (i < lines.length && lines[i].includes("|") && lines[i].trim()) {
        rows.push(split(lines[i]));
        i++;
      }
      blocks.push(
        <table key={key++} className="ask-table">
          <thead>
            <tr>
              {rows[0].map((cell, idx) => (
                <th key={idx}>{inline(cell, `th-${key}-${idx}`)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.slice(1).map((row, rowIdx) => (
              <tr key={rowIdx}>
                {row.map((cell, idx) => (
                  <td key={idx}>{inline(cell, `td-${key}-${rowIdx}-${idx}`)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      );
      continue;
    }
    if (LIST_ITEM.test(line)) {
      const { entries, next } = readList(lines, i);
      i = next;
      blocks.push(...renderList(entries, `l-${key++}`));
      continue;
    }
    if (!line.trim()) {
      i++;
      continue;
    }
    const para: string[] = [line];
    i++;
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^#{1,6}\s/.test(lines[i]) &&
      !lines[i].trimStart().startsWith("```") &&
      !LIST_ITEM.test(lines[i]) &&
      !/^\s*>/.test(lines[i]) &&
      !RULE.test(lines[i]) &&
      !(lines[i].includes("|") && i + 1 < lines.length && /^\s*\|?\s*:?-{3,}/.test(lines[i + 1]))
    ) {
      para.push(lines[i]);
      i++;
    }
    blocks.push(<p key={key++}>{withBreaks(para, `p-${key}`)}</p>);
  }

  return <div className="ask-md">{blocks}</div>;
}

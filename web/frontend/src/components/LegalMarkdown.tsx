import type { ReactNode } from "react";

/** Minimal markdown (headings, paragraphs, lists, blockquote, hr) for legal pages. */
export function renderLegalMarkdown(source: string): ReactNode[] {
  const lines = source.replace(/\r\n/g, "\n").split("\n");
  const out: ReactNode[] = [];
  let i = 0;
  let key = 0;

  while (i < lines.length) {
    const line = lines[i];

    if (line.startsWith("# ")) {
      out.push(<h1 key={key++}>{inline(line.slice(2))}</h1>);
      i++;
      continue;
    }
    if (line.startsWith("## ")) {
      out.push(<h2 key={key++}>{inline(line.slice(3))}</h2>);
      i++;
      continue;
    }
    if (line.startsWith("> ")) {
      const parts: string[] = [];
      while (i < lines.length && lines[i].startsWith("> ")) {
        parts.push(lines[i].slice(2));
        i++;
      }
      out.push(
        <blockquote key={key++} className="legal-note">
          {parts.map((p, j) => (
            <p key={j}>{inline(p)}</p>
          ))}
        </blockquote>,
      );
      continue;
    }
    if (line.trim() === "---") {
      out.push(<hr key={key++} />);
      i++;
      continue;
    }
    if (line.startsWith("- ")) {
      const items: string[] = [];
      while (i < lines.length && lines[i].startsWith("- ")) {
        items.push(lines[i].slice(2));
        i++;
      }
      out.push(
        <ul key={key++}>
          {items.map((item) => (
            <li key={item.slice(0, 24)}>{inline(item)}</li>
          ))}
        </ul>,
      );
      continue;
    }
    if (line.trim() === "") {
      i++;
      continue;
    }
  const para: string[] = [];
    while (i < lines.length && lines[i].trim() !== "" && !lines[i].startsWith("#") && !lines[i].startsWith("- ") && !lines[i].startsWith("> ")) {
      para.push(lines[i]);
      i++;
    }
    out.push(<p key={key++}>{inline(para.join(" "))}</p>);
  }

  return out;
}

function inline(text: string): ReactNode {
  const parts: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|\*[^*]+\*|`[^`]+`|\[[^\]]+\]\([^)]+\)|https?:\/\/[^\s)]+|ed@narna\.org)/g;
  let last = 0;
  let m: RegExpExecArray | null;
  let k = 0;
  while ((m = re.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const tok = m[0];
    if (tok.startsWith("**")) {
      parts.push(<strong key={k++}>{tok.slice(2, -2)}</strong>);
    } else if (tok.startsWith("*")) {
      parts.push(<em key={k++}>{tok.slice(1, -1)}</em>);
    } else if (tok.startsWith("`")) {
      parts.push(<code key={k++}>{tok.slice(1, -1)}</code>);
    } else if (tok.startsWith("[")) {
      const label = tok.match(/^\[([^\]]+)\]/)?.[1] ?? tok;
      const href = tok.match(/\(([^)]+)\)/)?.[1] ?? "#";
      parts.push(
        <a key={k++} href={href}>
          {label}
        </a>,
      );
    } else if (tok === "ed@narna.org") {
      parts.push(
        <a key={k++} href="mailto:ed@narna.org">
          ed@narna.org
        </a>,
      );
    } else if (tok.startsWith("http")) {
      parts.push(
        <a key={k++} href={tok} target="_blank" rel="noreferrer">
          {tok}
        </a>,
      );
    } else {
      parts.push(tok);
    }
    last = m.index + tok.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts.length === 1 ? parts[0] : parts;
}

export default function LegalMarkdown({ source }: { source: string }) {
  return <article className="legal-doc">{renderLegalMarkdown(source)}</article>;
}
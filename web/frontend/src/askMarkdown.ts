/** Small, escaped Markdown renderer for Ask answers. */

function escapeHtml(value: string): string {
  return value
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function renderInline(value: string): string {
  let out = escapeHtml(value);
  out = out.replace(/`([^`]+)`/g, "<code>$1</code>");
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>");
  out = out.replace(
    /\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)/g,
    '<a href="$2" target="_blank" rel="noreferrer">$1</a>'
  );
  return out;
}

export function renderAskMarkdown(source: string): string {
  const text = String(source || "").replace(/\r\n/g, "\n");
  const fences: string[] = [];
  const withFences = text.replace(/```([a-zA-Z0-9_-]*)\n?([\s\S]*?)```/g, (_m, lang, code) => {
    const idx = fences.length;
    const label = lang ? `<span class="ask-code-lang">${escapeHtml(lang)}</span>` : "";
    fences.push(`<pre class="ask-code">${label}<code>${escapeHtml(String(code).replace(/\n$/, ""))}</code></pre>`);
    return `\u0000FENCE${idx}\u0000`;
  });

  const blocks = withFences.split(/\n{2,}/);
  const html = blocks
    .map((block) => {
      const trimmed = block.trim();
      if (!trimmed) return "";
      const fence = trimmed.match(/^\u0000FENCE(\d+)\u0000$/);
      if (fence) return fences[Number(fence[1])] || "";
      const lines = trimmed.split("\n");
      if (lines.every((line) => /^\s*[-*]\s+/.test(line))) {
        const items = lines.map((line) => `<li>${renderInline(line.replace(/^\s*[-*]\s+/, ""))}</li>`).join("");
        return `<ul>${items}</ul>`;
      }
      if (lines.every((line) => /^\s*\d+\.\s+/.test(line))) {
        const items = lines.map((line) => `<li>${renderInline(line.replace(/^\s*\d+\.\s+/, ""))}</li>`).join("");
        return `<ol>${items}</ol>`;
      }
      if (/^#{1,3}\s+/.test(trimmed) && !trimmed.includes("\n")) {
        const level = trimmed.match(/^#+/)?.[0].length || 1;
        return `<h${level + 2}>${renderInline(trimmed.replace(/^#{1,3}\s+/, ""))}</h${level + 2}>`;
      }
      return `<p>${lines.map((line) => renderInline(line)).join("<br>")}</p>`;
    })
    .join("");

  return html.replace(/\u0000FENCE(\d+)\u0000/g, (_m, idx) => fences[Number(idx)] || "");
}

export function readApiError(raw: string): string {
  const text = String(raw || "").trim();
  if (!text) return "Ask failed";
  try {
    const parsed = JSON.parse(text) as { detail?: unknown; error?: unknown };
    const detail = parsed.detail ?? parsed.error;
    if (typeof detail === "string" && detail.trim()) return detail;
    if (detail && typeof detail === "object" && "message" in detail) {
      const message = (detail as { message?: unknown }).message;
      if (typeof message === "string" && message.trim()) return message;
    }
  } catch {
    // Keep the original text when the body is not JSON.
  }
  return text;
}

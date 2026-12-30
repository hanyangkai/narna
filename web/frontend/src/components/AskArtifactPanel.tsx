import { useEffect, useMemo, useRef, useState } from "react";
import type { AskArtifact } from "../askArtifacts";
import { AskMarkdown } from "./AskMarkdown";

type Props = {
  artifact: AskArtifact | null;
  open: boolean;
  width: number;
  onWidthChange: (width: number) => void;
  onClose: () => void;
  onExportPptx: (artifact: AskArtifact) => Promise<void>;
};

function downloadText(filename: string, content: string, mime = "text/plain;charset=utf-8") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function MermaidPreview({ source }: { source: string }) {
  const doc = `<!DOCTYPE html><html><head>
<meta charset="utf-8"/>
<script type="module">
  import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@11/dist/mermaid.esm.min.mjs";
  mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "neutral" });
  const el = document.getElementById("root");
  try {
    const { svg } = await mermaid.render("m1", ${JSON.stringify(source)});
    el.innerHTML = svg;
  } catch (err) {
    el.textContent = String(err?.message || err || "Mermaid render failed");
  }
</script></head><body style="margin:0;padding:1rem;font:14px/1.4 system-ui"><div id="root">Rendering…</div></body></html>`;
  return <iframe title="Mermaid preview" className="ask-artifact-frame" sandbox="allow-scripts" srcDoc={doc} />;
}

export default function AskArtifactPanel({
  artifact,
  open,
  width,
  onWidthChange,
  onClose,
  onExportPptx,
}: Props) {
  const [tab, setTab] = useState<"preview" | "source">("preview");
  const [copied, setCopied] = useState(false);
  const [exporting, setExporting] = useState(false);
  const dragRef = useRef<{ startX: number; startW: number } | null>(null);

  useEffect(() => {
    setTab("preview");
    setCopied(false);
  }, [artifact?.id]);

  const preview = useMemo(() => {
    if (!artifact) return null;
    if (artifact.kind === "html") {
      return (
        <iframe
          title={artifact.title}
          className="ask-artifact-frame"
          sandbox="allow-scripts allow-downloads"
          srcDoc={artifact.content}
        />
      );
    }
    if (artifact.kind === "svg") {
      const doc = `<!DOCTYPE html><html><body style="margin:0;display:grid;place-items:center;min-height:100vh;background:#fff">${artifact.content}</body></html>`;
      return <iframe title={artifact.title} className="ask-artifact-frame" sandbox="" srcDoc={doc} />;
    }
    if (artifact.kind === "mermaid") return <MermaidPreview source={artifact.content} />;
    if (artifact.kind === "markdown" || artifact.kind === "table") {
      return (
        <div className="ask-artifact-md">
          <AskMarkdown source={artifact.content} />
        </div>
      );
    }
    return (
      <pre className="ask-artifact-source">
        <code>{artifact.content}</code>
      </pre>
    );
  }, [artifact]);

  if (!open || !artifact) return null;

  const onCopy = async () => {
    try {
      await navigator.clipboard.writeText(artifact.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1200);
    } catch {
      /* ignore */
    }
  };

  const ext =
    artifact.kind === "html"
      ? "html"
      : artifact.kind === "svg"
        ? "svg"
        : artifact.kind === "mermaid"
          ? "mmd"
          : artifact.language || "txt";

  return (
    <aside className="ask-artifact-pane" style={{ width }} aria-label="Artifacts">
      <div
        className="ask-artifact-resizer"
        role="separator"
        aria-orientation="vertical"
        onPointerDown={(e) => {
          dragRef.current = { startX: e.clientX, startW: width };
          (e.target as HTMLElement).setPointerCapture(e.pointerId);
        }}
        onPointerMove={(e) => {
          if (!dragRef.current) return;
          const next = Math.min(720, Math.max(280, dragRef.current.startW + (dragRef.current.startX - e.clientX)));
          onWidthChange(next);
        }}
        onPointerUp={() => {
          dragRef.current = null;
        }}
      />
      <header className="ask-artifact-head">
        <div>
          <strong>{artifact.title}</strong>
          <small>{artifact.kind}</small>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onClose}>
          Close
        </button>
      </header>
      <div className="ask-artifact-tabs">
        <button type="button" className={tab === "preview" ? "active" : ""} onClick={() => setTab("preview")}>
          Preview
        </button>
        <button type="button" className={tab === "source" ? "active" : ""} onClick={() => setTab("source")}>
          Source
        </button>
      </div>
      <div className="ask-artifact-actions">
        <button type="button" className="btn btn-secondary" onClick={() => void onCopy()}>
          {copied ? "Copied" : "Copy"}
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          onClick={() => downloadText(`${artifact.title.replace(/\s+/g, "-").toLowerCase()}.${ext}`, artifact.content)}
        >
          Download
        </button>
        <button
          type="button"
          className="btn btn-secondary"
          disabled={exporting}
          onClick={() => {
            setExporting(true);
            void onExportPptx(artifact).finally(() => setExporting(false));
          }}
        >
          {exporting ? "Exporting…" : "Export PPTX"}
        </button>
      </div>
      <div className="ask-artifact-body">{tab === "preview" ? preview : <pre className="ask-artifact-source"><code>{artifact.content}</code></pre>}</div>
    </aside>
  );
}

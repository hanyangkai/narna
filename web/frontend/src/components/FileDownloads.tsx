import { useState } from "react";
import { exportArtifactFile, type MadeFile } from "../api";
import { useLang } from "../i18n";
import { OpenBoard } from "../pages/boards/OpenBoard";
import { EditFile } from "../pages/docs/EditFile";
import { KeepHere } from "../pages/spaces/SpaceCard";
import { ShareApp } from "./ShareApp";

const KIND: Record<string, string> = { xlsx: "Excel", docx: "Word", pptx: "PowerPoint", pdf: "PDF", html: "HTML", csv: "CSV", md: "Markdown" };

/** Download buttons for the files an answer made. */
export function FileDownloads({ files, apiKey }: { files?: MadeFile[]; apiKey?: string }) {
  const { t } = useLang();
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  if (!files?.length) return null;

  const download = async (file: MadeFile) => {
    setBusy(file.artifactId);
    setFailed(null);
    try {
      const { blob } = await exportArtifactFile(file.artifactId, file.format, apiKey);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      // Safari reads the address after the click returns.
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
    } catch {
      setFailed(file.artifactId);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="ask-artifact-cards">
      {files.map((file) => (
        <button key={file.artifactId} type="button" className="ask-artifact-card" disabled={busy === file.artifactId} onClick={() => void download(file)}>
          <strong>{file.title}</strong>
          <span>
            {failed === file.artifactId ? t("file.failed") : busy === file.artifactId ? t("file.busy") : `${t("file.download")} ${KIND[file.format] || file.format}`}
          </span>
        </button>
      ))}
      {apiKey && files.filter((file) => ["pptx", "xlsx", "csv"].includes(file.format)).map((file) => <OpenBoard key={`board-${file.artifactId}`} file={file} />)}
      {apiKey && files.filter((file) => file.format === "html").map((file) => <KeepHere key={`keep-${file.artifactId}`} artifactId={file.artifactId} apiKey={apiKey} />)}
      {files.filter((file) => file.format === "html").map((file) => <ShareApp key={`share-${file.artifactId}`} file={file} apiKey={apiKey} />)}
      {apiKey && files.filter((file) => ["docx", "xlsx", "csv", "md"].includes(file.format)).map((file) => <EditFile key={`edit-${file.artifactId}`} file={file} apiKey={apiKey} />)}
    </div>
  );
}

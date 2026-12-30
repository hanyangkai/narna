import { useState } from "react";
import { useNavigate } from "react-router-dom";
import type { MadeFile } from "../../api";
import { useLang } from "../../i18n";
import { createDoc } from "./docsApi";

/** Opens a file that an answer made as a document or sheet to edit. The same file opens the same document again. */
export function EditFile({ file, apiKey }: { file: MadeFile; apiKey: string }) {
  const { t } = useLang();
  const navigate = useNavigate();
  const [state, setState] = useState<"" | "busy" | "failed">("");
  const open = async () => {
    setState("busy");
    try {
      navigate(`/documents/${(await createDoc(apiKey, { artifactId: file.artifactId })).id}`);
    } catch {
      setState("failed");
    }
  };
  return (
    <button type="button" className="ask-artifact-card" disabled={state === "busy"} onClick={() => void open()}>
      <strong>{t("file.edit")}: {file.title}</strong>
      <span>{state === "failed" ? t("share.error.other") : t("file.editLead")}</span>
    </button>
  );
}

import { useEffect, useState } from "react";
import { createWorkflow, listShopRoutines, tryShopRoutine, type ShopRoutine } from "../../api";
import { AskMarkdown } from "../../components/AskMarkdown";
import { useT } from "../../i18n";
import type { TranslationKey } from "../../i18n/en";

function plainError(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  try {
    const parsed = JSON.parse(raw) as { detail?: unknown };
    return typeof parsed.detail === "string" ? parsed.detail : raw;
  } catch {
    return raw;
  }
}

/** Ready-made shop routines. The preview uses the shop's own records, and saving needs a second tap. */
export function ShopRoutines({ apiKey, savedCount, onSaved }: { apiKey: string; savedCount: number; onSaved: () => void }) {
  const t = useT();
  const [rows, setRows] = useState<ShopRoutine[]>([]);
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const [confirming, setConfirming] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState<string | null>(null);

  // Saving or deleting a routine changes which ones are on.
  useEffect(() => {
    listShopRoutines(apiKey).then(setRows).catch(() => setRows([]));
  }, [apiKey, savedCount]);

  if (rows.length === 0) return null;

  const label = (row: ShopRoutine, part: "name" | "lead") => t(`shopRoutine.${row.id}.${part}` as TranslationKey);
  const when = (row: ShopRoutine) => `${t(row.schedule.startsWith("every monday") ? "workflow.when.monday" : "workflow.when.daily")} ${row.schedule.slice(-5)}`;

  const act = async (key: string, work: () => Promise<void>) => {
    setBusy(key);
    setError(null);
    try {
      await work();
    } catch (err) {
      setError(plainError(err));
    } finally {
      setBusy("");
    }
  };

  return (
    <section className="app-workflow-stage">
      <h3>{t("shopRoutine.title")}</h3>
      <p className="app-muted">{t("shopRoutine.lead")}</p>
      {error && <p className="app-error-inline" role="alert">{error}</p>}
      <ul className="app-routine-list">
        {rows.map((row) => (
          <li key={row.id} className="app-work-card">
            <div className="app-work-head"><strong>{label(row, "name")}</strong><span className="app-work-status">{when(row)}</span></div>
            <p className="app-muted">{label(row, "lead")}</p>
            {previews[row.id] ? <div className="app-routine-preview"><AskMarkdown source={previews[row.id]} /></div> : null}
            {confirming === row.id ? <p>{t("shopRoutine.confirm").replace("{when}", when(row)).replace("{zone}", /Ho_Chi_Minh|Saigon/.test(row.timezone) ? t("shopRoutine.vnTime") : row.timezone)}</p> : null}
            <div className="app-work-actions">
              <button type="button" disabled={busy !== ""} onClick={() => void act(`try-${row.id}`, async () => {
                const text = await tryShopRoutine(row.id, apiKey);
                setPreviews((prev) => ({ ...prev, [row.id]: text }));
              })}>{busy === `try-${row.id}` ? t("shopRoutine.trying") : t("shopRoutine.try")}</button>
              {row.workflowId ? <span className="app-muted">{t("shopRoutine.on")}</span> : confirming === row.id ? (
                <>
                  <button type="button" className="is-main" disabled={busy !== ""} onClick={() => void act(`save-${row.id}`, async () => {
                    await createWorkflow({ name: label(row, "name"), nodes: row.nodes }, apiKey);
                    setConfirming("");
                    onSaved();
                  })}>{t("shopRoutine.save")}</button>
                  <button type="button" onClick={() => setConfirming("")}>{t("chat.cancel")}</button>
                </>
              ) : <button type="button" className="is-main" disabled={busy !== ""} onClick={() => setConfirming(row.id)}>{t("shopRoutine.turnOn")}</button>}
            </div>
          </li>
        ))}
      </ul>
    </section>
  );
}

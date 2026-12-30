import type { TranslationKey } from "../i18n";

/** Plain-language name for a tool. Null means the step is internal and is not shown. */
export function stepKey(tool: string): TranslationKey | null {
  if (tool === "find_tools" || tool.startsWith("skill_") || tool === "uuid" || tool === "hash" || tool === "datetime_now") return null;
  if (tool === "service_search") return "step.service";
  if (tool.startsWith("web_") || tool === "read_url_head") return "step.web";
  if (tool.startsWith("browser_")) return "step.browser";
  if (/^(gmail|outlook)_/.test(tool)) return "step.email";
  if (/calendar/.test(tool)) return "step.calendar";
  if (tool.startsWith("social_")) return "step.social";
  if (tool.startsWith("workflow_") || tool === "schedule_job" || tool === "jobs_list") return "step.routine";
  if (/^(image_gen|vision_describe)$/.test(tool)) return "step.image";
  if (/^(calculator|code_exec|execute_code|shell_exec|json_query)$/.test(tool)) return "step.compute";
  if (/^(delegate_task|parallel_delegate)$/.test(tool)) return "step.delegate";
  if (/^(knowledge_search|memory_|profile_get|task_list|project_list|artifact_list|workspace_list|workspace_read|grep_workspace|space_list|space_read)/.test(tool)) return "step.read";
  if (tool === "file_create") return "step.file";
  if (/^(task_|project_|artifact_|knowledge_ingest|workspace_write|profile_set|space_write)/.test(tool)) return "step.save";
  return "step.app";
}

export type StepResult = { key: TranslationKey; failed: boolean; connectPath?: string; account?: string };

/** One line per kind of step. A kind counts as failed only when none of its calls worked. */
export function summarizeSteps(tools: Array<{ tool: string; result?: unknown }>): StepResult[] {
  const rows = new Map<TranslationKey, StepResult>();
  for (const item of tools) {
    const key = stepKey(item.tool);
    if (!key) continue;
    const result = (item.result && typeof item.result === "object" ? item.result : {}) as {
      ok?: boolean; needsApproval?: boolean; code?: string; connectPath?: string; accountLabel?: string;
    };
    if (result.needsApproval) continue;
    const row = rows.get(key) || { key, failed: true };
    if (result.ok !== false) row.failed = false;
    if (result.code === "not_connected") row.connectPath = result.connectPath || "/connections";
    if (result.accountLabel) row.account = result.accountLabel;
    rows.set(key, row);
  }
  return [...rows.values()];
}

const STATUSES = [
  "failed", "error", "done", "running", "waiting_approval", "delegated", "cancelled", "canceled",
  "needs_human", "queued", "checking", "completed", "blocked",
];

export function statusWord(t: (key: TranslationKey) => string, status?: string): string {
  return status && STATUSES.includes(status) ? t(`runs.status.${status}` as TranslationKey) : t("runs.unknown");
}

/** What the owner is asked to approve, without raw tool names. */
export function approvalText(t: (key: TranslationKey) => string, item: { content?: string | null; action?: string | null }): string {
  const content = (item.content || "").trim();
  if (content && !(item.action && content.includes(item.action))) return content;
  const key = item.action ? stepKey(item.action) : null;
  return key ? t(key) : content || t("runs.unknown");
}

/** Why a company task stopped. The server sends English reasons; the owner reads their own language. */
export function blockedWords(t: (key: TranslationKey) => string, value?: string | null): string {
  const reason = value || "";
  if (reason.startsWith("Missing or unproven:")) {
    const checks = reason.slice("Missing or unproven:".length).trim();
    return checks.startsWith("The result answers the request") ? t("company.reasonUngraded") : `${t("company.reasonUnproven")}: ${checks}`;
  }
  if (reason.startsWith("The result says research was done")) return t("company.reasonUnsourced");
  if (reason.startsWith("The result says there is no information")) return t("company.reasonNoInfo");
  if (reason.startsWith("The result could not be checked")) return t("company.reasonUngraded");
  if (reason.startsWith("No live model")) return t("company.reasonNoModel");
  if (reason.startsWith("The draft says the writer used")) return t("company.reasonMadeUpUse");
  if (reason.startsWith("The draft says things about the product")) {
    const claims = /did not give: (.*?)\. Remove them/.exec(reason)?.[1];
    return claims ? `${t("company.reasonMadeUpClaim")} ${claims}.` : t("company.reasonMadeUpClaim");
  }
  if (reason.startsWith("The posts could not be read")) return t("company.reasonDraftFormat");
  if (reason.startsWith("Buyers would see commission")) return t("company.reasonPrivate");
  if (reason.startsWith("The opening line is blank")) return t("company.reasonOpening");
  if (reason.startsWith("The calendar has posts")) return t("company.reasonSchedule");
  if (reason.startsWith("The monthly AI budget")) return t("company.reasonBudget");
  if (reason.startsWith("The AI model was busy")) return t("company.reasonBusy");
  if (/timed out|sandbox|docker/i.test(reason)) return t("company.reasonStopped");
  if (/returned no result|has no result/.test(reason)) return t("company.reasonNoResult");
  if (/^Tool .* did not succeed/.test(reason)) return t("company.reasonTool");
  return reason;
}

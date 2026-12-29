/** Text helpers shared by the inbox and the care screens. */

export type QuickReply = { id: number; shortcut: string; text: string };

export type ButtonStyle = "quick" | "template";
export type CareButton = { title: string; type: "rule" | "url" | "human"; rule_id?: number | null; url?: string };
export type RuleRef = { id: number; name: string; scope: string; page_pk: number | null; enabled: boolean };

export const MAX_BUTTONS: Record<ButtonStyle, number> = { quick: 13, template: 3 };
export const blankButton = (): CareButton => ({ title: "", type: "rule", rule_id: null });

/** Keyword replies a button may lead to: for messages, and usable on the same Page (null = every Page). */
export function targetsFor(rules: RuleRef[], pagePk: number | null): RuleRef[] {
  return rules.filter((r) => r.scope === "message" && (r.page_pk === null || r.page_pk === pagePk));
}

/** Saved replies to offer while the owner types "/..." in the reply box. */
export function quickMatches(replies: QuickReply[], typed: string): QuickReply[] {
  if (!typed.startsWith("/")) return [];
  const key = typed.slice(1).trim().toLowerCase();
  return replies.filter((r) => r.shortcut.toLowerCase().startsWith(key)).slice(0, 6);
}

/** Fill {ten} and {shop}, and pick one wording from [a|b]. */
export function fillReply(text: string, customer: string, shop: string, pick: () => number = Math.random): string {
  const names: Record<string, string> = { ten: customer.trim() || "bạn", shop };
  return text
    .replace(/\[([^[\]]*\|[^[\]]*)\]/g, (_, options: string) => {
      const list = options.split("|");
      return list[Math.min(list.length - 1, Math.floor(pick() * list.length))].trim();
    })
    .replace(/\{([^{}]*)\}/g, (_, name: string) => names[name.trim()] ?? "")
    .trim();
}

export function minutesLabel(minutes: number, en: boolean): string {
  if (minutes % 1440 === 0) return `${minutes / 1440} ${en ? "day(s)" : "ngày"}`;
  if (minutes % 60 === 0) return `${minutes / 60} ${en ? "hour(s)" : "giờ"}`;
  return `${minutes} ${en ? "min" : "phút"}`;
}

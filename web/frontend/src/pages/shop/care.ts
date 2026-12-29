/** Text helpers shared by the inbox and the care screens. */

export type QuickReply = { id: number; shortcut: string; text: string };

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

/** Someone a chat message can be handed to by typing @ and a name. */
export type MentionTarget = { kind: "agent" | "company"; id: string; name: string };

function fold(text: string): string {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
}

/** What was typed after the last @, or null when the person is not naming anyone. An email address does not count. */
export function mentionQuery(text: string): string | null {
  const match = text.match(/(?:^|\s)@([^@\n]{0,40})$/);
  return match ? match[1] : null;
}

export function suggestTargets(targets: MentionTarget[], query: string, limit = 6): MentionTarget[] {
  const needle = fold(query.trim());
  return targets.filter((row) => fold(row.name).includes(needle)).slice(0, limit);
}

export function insertMention(text: string, name: string): string {
  return text.replace(/@[^@\n]*$/, `@${name} `);
}

/** The first person or company named in full, and the message without that name. */
export function findMention(text: string, targets: MentionTarget[]): { target: MentionTarget; rest: string } | null {
  const plain = text.normalize("NFC");
  const lowered = plain.toLowerCase();
  const byLength = [...targets].sort((a, b) => b.name.length - a.name.length);
  for (let at = plain.indexOf("@"); at >= 0; at = plain.indexOf("@", at + 1)) {
    if (at > 0 && !/\s/.test(plain[at - 1])) continue;
    for (const target of byLength) {
      const name = target.name.normalize("NFC").toLowerCase();
      const end = at + 1 + name.length;
      if (!name || !lowered.startsWith(name, at + 1) || /[\p{L}\p{N}]/u.test(plain[end] || "")) continue;
      const rest = `${plain.slice(0, at)}${plain.slice(end).replace(/^[\s,:]+/, "")}`.trim();
      return { target, rest };
    }
  }
  return null;
}

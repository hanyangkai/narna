/** Task status the shop API actually stores: open or done. Overdue is derived from due_at. */

export function taskIsOverdue(status: string, dueAt: string | null | undefined, now = Date.now()): boolean {
  if (status === "done" || !dueAt) return false;
  const at = Date.parse(dueAt);
  return Number.isFinite(at) && at < now;
}

export function taskStatusLabel(status: string, dueAt: string | null | undefined, now = Date.now()): string {
  if (status === "done") return "Xong";
  if (taskIsOverdue(status, dueAt, now)) return "Quá hạn";
  return "Đang mở";
}

export function toTaskDueAt(localValue: string): string | null {
  const value = localValue.trim();
  if (!value) return null;
  return value.length === 16 ? `${value}:00` : value;
}

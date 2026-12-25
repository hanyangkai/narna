import { describe, expect, it } from "vitest";
import { taskIsOverdue, taskStatusLabel, toTaskDueAt } from "./taskState";

describe("shop task state", () => {
  const now = Date.parse("2026-12-20T05:00:00Z");

  it("marks an open task overdue only after its due time", () => {
    expect(taskIsOverdue("open", "2026-12-20T04:00:00Z", now)).toBe(true);
    expect(taskIsOverdue("open", "2026-12-20T06:00:00Z", now)).toBe(false);
    expect(taskIsOverdue("done", "2026-12-20T04:00:00Z", now)).toBe(false);
    expect(taskIsOverdue("open", null, now)).toBe(false);
  });

  it("keeps the stored status labels and adds the derived overdue label", () => {
    expect(taskStatusLabel("done", "2026-12-20T04:00:00Z", now)).toBe("Xong");
    expect(taskStatusLabel("open", "2026-12-20T04:00:00Z", now)).toBe("Quá hạn");
    expect(taskStatusLabel("open", null, now)).toBe("Đang mở");
  });

  it("sends a datetime-local value the task API can store", () => {
    expect(toTaskDueAt("2030-01-02T09:00")).toBe("2030-01-02T09:00:00");
    expect(toTaskDueAt("")).toBeNull();
  });
});

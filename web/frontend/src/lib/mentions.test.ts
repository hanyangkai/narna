import { describe, expect, it } from "vitest";
import { findMention, insertMention, mentionQuery, suggestTargets, type MentionTarget } from "./mentions";

const TEAM: MentionTarget[] = [
  { kind: "agent", id: "a1", name: "Quản lý marketing" },
  { kind: "agent", id: "a2", name: "Quản lý" },
  { kind: "company", id: "c1", name: "Tiệm Na" },
];

describe("mentions", () => {
  it("opens on @ and stays closed for an email address", () => {
    expect(mentionQuery("@")).toBe("");
    expect(mentionQuery("nhờ @quan ly")).toBe("quan ly");
    expect(mentionQuery("gửi cho na@gmail.com")).toBeNull();
    expect(mentionQuery("chào em")).toBeNull();
  });

  it("finds a name without Vietnamese marks and fills it in", () => {
    expect(suggestTargets(TEAM, "quan ly mar").map((row) => row.id)).toEqual(["a1"]);
    expect(insertMention("nhờ @quan", "Quản lý")).toBe("nhờ @Quản lý ");
  });

  it("picks the longest full name and leaves the task", () => {
    expect(findMention("@Quản lý marketing viết bài", TEAM)).toEqual({ target: TEAM[0], rest: "viết bài" });
    expect(findMention("@tiệm na, lên kế hoạch tháng 1", TEAM)).toEqual({ target: TEAM[2], rest: "lên kế hoạch tháng 1" });
    expect(findMention("@Quản lýx viết bài", TEAM)).toBeNull();
    expect(findMention("mail a@Tiệm Na", TEAM)).toBeNull();
  });
});

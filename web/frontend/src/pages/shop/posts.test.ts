import { describe, expect, it } from "vitest";
import { mergePosts } from "./posts";

const draft = { id: 2, status: "draft" };
const old = { id: 1, status: "published" };

describe("mergePosts", () => {
  it("puts a post saved just now on top, before the list is loaded again", () => {
    expect(mergePosts([old], [draft])).toEqual([draft, old]);
  });
  it("replaces the old status after publishing and never lists a post twice", () => {
    const published = { ...draft, status: "published" };
    expect(mergePosts([draft, old], [published])).toEqual([published, old]);
  });
  it("still shows a saved post when the list never loaded", () => {
    expect(mergePosts(undefined, [draft])).toEqual([draft]);
  });
  it("keeps the loaded list as it is when nothing changed", () => {
    expect(mergePosts([draft, old], [])).toEqual([draft, old]);
  });
});
